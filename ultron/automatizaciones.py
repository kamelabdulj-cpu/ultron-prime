"""Automatizaciones: disparador + condición + acciones. Nacen pausadas; las activa el usuario."""
import datetime as dt, json, re, threading, time, uuid
from . import avisos, bus, memoria
from .base import LOCK, config, load, save

MAX_POR_HORA = 20
DISPARADORES = ("hora", "cada", "evento", "proceso_abre", "proceso_cierra", "inicio")
CADENA = threading.local()


def todas():
    return load("automatizaciones.json", [])


def _guardar(r):
    save("automatizaciones.json", r)


def validar(r):
    from . import cerebro
    d, c = r.get("disparador") or {}, cerebro.catalogo()
    if not str(r.get("nombre", "")).strip() or d.get("tipo") not in DISPARADORES:
        raise ValueError("Falta el nombre o el disparador.")
    v = str(d.get("valor", ""))
    if d["tipo"] == "hora" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError("La hora debe tener el formato 08:30.")
    if d["tipo"] == "cada" and not (v.isdigit() and 5 <= int(v) <= 10080):
        raise ValueError("El intervalo debe estar entre 5 y 10080 minutos.")
    if d["tipo"] in ("evento", "proceso_abre", "proceso_cierra") and not v.strip():
        raise ValueError("Falta indicar qué evento o programa.")
    if r.get("perfil") and r["perfil"] not in avisos.PERFILES:
        raise ValueError("Ese perfil no existe.")
    if not isinstance(r.get("acciones"), list) or not 1 <= len(r["acciones"]) <= 6:
        raise ValueError("Indica entre 1 y 6 acciones.")
    for a in r["acciones"]:
        h = c.get(a.get("herramienta"))
        if not h or not isinstance(a.get("args", {}), dict):
            raise ValueError(f"No existe la acción {a.get('herramienta')}.")
        if h["solo_usuario"]:
            raise ValueError(f"{a['herramienta']} solo puede ejecutarse por orden tuya en el momento.")
        if h["confirmar"](**a.get("args", {})):
            raise ValueError(f"{a['herramienta']} exige confirmación y no puede automatizarse.")
    return {"id": r.get("id") or uuid.uuid4().hex[:10], "nombre": r["nombre"].strip()[:80], "activa": bool(r.get("activa")),
            "disparador": {"tipo": d["tipo"], "valor": v.strip().lower() if d["tipo"] != "hora" else v}, "perfil": r.get("perfil") or "",
            "acciones": [{"herramienta": a["herramienta"], "args": a.get("args", {})} for a in r["acciones"]],
            "ultima": r.get("ultima", 0), "resultado": r.get("resultado", ""), "corridas": r.get("corridas", [])}


def crear(r):
    n = validar({**r, "id": None, "activa": False})
    with LOCK:
        _guardar([*todas(), n])
    return n


def cambiar(id, **c):
    with LOCK:
        r = todas()
        for i, x in enumerate(r):
            if x["id"] == id:
                r[i] = validar({**x, **c})
                _guardar(r)
                return r[i]
    raise ValueError("Esa automatización no existe.")


def borrar(id):
    with LOCK:
        _guardar([x for x in todas() if x["id"] != id])


def ejecutar(r, motivo):
    from . import cerebro
    ahora = time.time()
    corridas = [t for t in r["corridas"] if t > ahora - 3600]
    if len(corridas) >= MAX_POR_HORA:
        _anotar(r["id"], activa=False, resultado="Pausada: se ejecutó demasiadas veces en una hora.")
        avisos.avisar(f"Pausé «{r['nombre']}»", "Se repetía demasiado.", "alta", "automatizaciones")
        return
    _anotar(r["id"], ultima=ahora, corridas=[*corridas, ahora])
    CADENA.activa = True
    try:
        for a in r["acciones"]:
            e = cerebro.ejecutar(a["herramienta"], a["args"], f"Automatización «{r['nombre']}» ({motivo})", autonoma=True)
            if not e["ok"]:
                time.sleep(1)  # un único reintento, solo para lecturas: repetir una acción podría duplicarla
                if cerebro.catalogo().get(a["herramienta"], {}).get("lectura"):
                    e = cerebro.ejecutar(a["herramienta"], a["args"], f"Automatización «{r['nombre']}» (reintento)", autonoma=True)
            _anotar(r["id"], resultado=e["texto"][:200])
            if not e["ok"]:
                avisos.avisar(f"Falló «{r['nombre']}»", e["texto"][:200], "alta", "automatizaciones", "fallo-" + r["id"])
                break
    finally:
        CADENA.activa = False


def _anotar(id, **c):
    with LOCK:
        r = todas()
        for x in r:
            if x["id"] == id:
                x.update(c)
        _guardar(r)


def _toca(r):
    return r["activa"] and not config().get("automatizaciones_pausadas") and not config()["parada"] \
        and (not r["perfil"] or r["perfil"] == config()["perfil"])


def al_evento(ev):
    if ev["modulo"] == "automatizaciones" or ev["tipo"] == "perfil" and time.time() - AL_ULTIMO.get("perfil", 0) < 5:
        return  # evita que una regla se dispare a sí misma cambiando de perfil
    for r in todas():
        d = r["disparador"]
        if not _toca(r) or time.time() - r["ultima"] < 30:
            continue
        if (d["tipo"] in ("proceso_abre", "proceso_cierra") and ev["tipo"] == d["tipo"] and ev["datos"].get("proceso", "").removesuffix(".exe") == d["valor"].removesuffix(".exe")) \
                or (d["tipo"] == "evento" and f"{ev['modulo']}.{ev['tipo']}" == d["valor"]):
            if any(a["herramienta"] == "cambiar_perfil" for a in r["acciones"]):
                AL_ULTIMO["perfil"] = time.time()
            threading.Thread(target=ejecutar, args=(r, ev["tipo"]), daemon=True).start()


AL_ULTIMO = {}


def reloj(ahora=None):
    ahora = ahora or dt.datetime.now()
    for r in todas():
        d = r["disparador"]
        if not _toca(r):
            continue
        if d["tipo"] == "hora" and f"{ahora:%H:%M}" == d["valor"] and ahora.timestamp() - r["ultima"] > 90 \
                or d["tipo"] == "cada" and ahora.timestamp() - r["ultima"] >= int(d["valor"]) * 60:
            ejecutar(r, "reloj")


def bucle():
    for r in todas():
        if _toca(r) and r["disparador"]["tipo"] == "inicio":
            ejecutar(r, "inicio")
    while True:
        try:
            reloj()
        except Exception as e:
            memoria.registrar("automatizaciones", "", "falló", repr(e), "sistema")
        time.sleep(15)


def iniciar():
    bus.escuchar(al_evento)
    threading.Thread(target=bucle, daemon=True).start()
