"""Autoconocimiento: qué es ULTRON ahora mismo. No guarda estado propio: pregunta a quien lo tiene.
Lo único que anota es qué modelo atendió de verdad cada petición. Lo que no se puede saber va como None, con su motivo."""
import json, os, re, shutil, socket, sys, threading, time, urllib.request
from importlib import util
from pathlib import Path
from urllib.parse import urlsplit
from . import VERSION, auriculares, avisos, local, memoria, modulos, movil, musica, proveedores as prov, vision
from .base import BASE, WIN, config, plain

LM = "http://127.0.0.1:1234"   # dirección de fábrica de LM Studio
ULTIMA = {}                    # canal -> última petición que un modelo respondió ahí; «» es la charla principal
USADOS = {}                    # (proveedor, modelo) -> {veces, ts}, desde que arrancó el núcleo
TEMA = {"tema": "", "ts": 0}   # para entender «¿y cuáles son sus nombres?»
_red = {"ts": 0, "datos": {}}
_uno = threading.Lock()


# ---------- la petición actual ----------
def nombre_modelo(p):
    """El de la IA de este PC sale del archivo que se carga, no de la configuración."""
    cual = prov.INFO[p].get("local")
    return _limpio(local.MODELOS[cual]) if cual else prov.modelo(p)


def _limpio(archivo):
    return re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", re.split(r"[\\/]", str(archivo))[-1], flags=re.I)


def anotar(p, pedido, r, ms):
    """Lo llama proveedores.pedir tras cada respuesta: quién la dio, con los datos de esa misma petición."""
    ahora = time.time()
    r["peticion"] = {"proveedor": p, "nombre": prov.INFO[p]["nombre"], "tipo": prov.INFO[p]["tipo"], "modelo": pedido, "servidor": _limpio(r["modelo"]) if r.get("modelo") else None, "ts": ahora, "ms": int(ms)}
    u = USADOS.setdefault((p, pedido), {"veces": 0, "ts": 0})
    u.update(veces=u["veces"] + 1, ts=ahora)


def fijar(canal, r):
    """La petición pertenece a una conversación concreta: lo que use un agente no cambia lo que se dice de la charla."""
    if r.get("peticion"):
        ULTIMA[canal] = r["peticion"]


def linea(p, texto, con_acciones):
    """Se añade al contexto de cada petición: quién la atiende de verdad y en qué modo."""
    t = (f"\nDatos reales de esta petición: la atiende el modelo «{nombre_modelo(p) or 'sin identificar'}», proveedor {prov.INFO[p]['nombre']} ({_tipo(p)}). {_motor(p)}"
         f"Modo de conversación: {'IA sin restricciones' if p == 'qwen_libre' else 'IA normal'}. Si preguntan qué modelo o proveedor eres, responde con esto y no con lo que creas saber de ti.")
    if SOBRE_MI.search(plain(texto)):
        t += f"\nEstado real de ULTRON, leído ahora.{_datos(plain(texto))}\nPara lo que falte consulta las herramientas mi_* y mis_*; no lo supongas. Un agente y un módulo son cosas distintas." if con_acciones else "\nEstado real de ULTRON, leído ahora:\n" + resumen()
    return t


def sin_estado_viejo(texto, mensajes):
    """Al preguntar por ULTRON se quitan las respuestas anteriores sobre lo mismo: describen otro momento y el modelo las copia, aciertos y errores."""
    if not SOBRE_MI.search(plain(texto)):
        return mensajes
    out, viejo = [], False
    for m in mensajes:
        if m["rol"] == "user":
            viejo = bool(SOBRE_MI.search(plain(m["texto"])))
        if not viejo:
            out.append(m)
    return out


def _motor(p):
    """Qué programa sirve el modelo. Sin esto, el modelo se inventa uno conocido."""
    if prov.INFO[p].get("local"):
        return f"Lo sirve llama.cpp (llama-server) en el puerto {local.PUERTO}, {'encendido por ULTRON' if local.viva() else 'abierto aparte por el usuario'}; no es Ollama ni LM Studio. "
    return ""


def _tipo(p):
    return "en este PC, sin internet" if prov.INFO[p]["tipo"] == "local" else "por internet"


def siguiente():
    """(proveedor o None, motivo): quién atendería el próximo mensaje si nada cambia."""
    if local.libre():
        ok, motivo = prov.disponible("qwen_libre")
        return ("qwen_libre", motivo) if ok else (None, f"IA sin restricciones: {motivo}")
    hay = prov.candidatos(4000, True) or prov.candidatos(4000)
    if hay:
        return hay[0], prov.disponible(hay[0])[1]
    return None, "; ".join(f"{prov.INFO[p]['nombre']}: {prov.disponible(p)[1]}" for p in prov.MODOS.get(config()["modo"], []))


# ---------- modelos ----------
def _cuantos(texto):
    m = re.search(r"(?:UD-)?(I?Q\d(?:_[0-9A-Z]+)*|BF16|F16|F32)$", texto, re.I)
    return m[0] if m else None


def _en_disco():
    carpeta, grupos = local.carpeta() / "modelo", {}
    if not carpeta.is_dir():
        return [], f"no existe la carpeta {carpeta}"
    for f in sorted(carpeta.rglob("*")):
        base = re.sub(r"\.(part|tmp|crdownload|download|aria2)$", "", f.name, flags=re.I)
        if f.is_file() and base.lower().endswith(".gguf"):
            m = re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})\.gguf", base, re.I)
            g = grupos.setdefault((f.parent, m[1] if m else base[:-5]), {"partes": {}, "total": int(m[3]) if m else 1, "a_medias": 0})
            if base != f.name:
                g["a_medias"] += 1
            else:
                g["partes"][int(m[2]) if m else 1] = f
    out, conf = [], {_limpio(v): k for k, v in local.MODELOS.items()}
    for (_, nombre), g in grupos.items():
        datos = {f: f.stat() for f in g["partes"].values()}
        malos = [f.name for f, s in datos.items() if not s.st_size or not _es_gguf(f)]
        faltan = [n for n in range(1, g["total"] + 1) if n not in g["partes"]]
        motivo = "; ".join(x for x in ((f"faltan {len(faltan)} de {g['total']} partes" if faltan else ""), (f"archivo dañado o vacío: {', '.join(malos)}" if malos else ""), ("hay una descarga a medias" if g["a_medias"] else "")) if x)
        cual, vision = conf.get(nombre), "mmproj" in nombre.lower()
        ctx = local.orden(cual) if cual else []
        usado = next((u for (p, _), u in USADOS.items() if cual and prov.INFO.get(p, {}).get("local") == cual), None)
        out.append({"nombre": nombre, "origen": "IA de este PC", "clase": "complemento de visión" if vision else "conversación", "papel": local.NOMBRES.get(cual),
                    "instalado": not motivo, "incompleto": motivo or None, "bytes": sum(s.st_size for s in datos.values()), "partes": g["total"], "cuantizacion": _cuantos(nombre),
                    "contexto": int(ctx[ctx.index("-c") + 1]) if "-c" in ctx else None, "sin_contexto": None if "-c" in ctx else "ULTRON no lo tiene configurado, así que no fija su contexto",
                    "configurado": bool(cual), "cargado": bool(cual) and not local.E["encendiendo"] and (local.viva() and local.E["modelo"] == cual or not local.viva() and _red["datos"].get("abierta") == cual),
                    "usado": usado, "_archivos": {(s.st_dev, s.st_ino): s.st_size for s in datos.values()}})
    return sorted(out, key=lambda m: (m["clase"] != "conversación", list(local.NOMBRES.values()).index(m["papel"]) if m["papel"] else 9, m["nombre"])), None


def _es_gguf(f):
    try:
        with open(f, "rb") as a:
            return a.read(4) == b"GGUF"
    except OSError:
        return False


def _json(url):
    with urllib.request.urlopen(url, timeout=1.2) as r:
        return json.load(r)


def _servicios(buscar=False):
    """Ollama, LM Studio y la IA que el usuario haya abierto aparte. Se pregunta a la vez y se recuerda un minuto."""
    with _uno:
        if not buscar and time.time() - _red["ts"] < 60:
            return _red["datos"]
        d = {"ollama": None, "lmstudio": None, "abierta": ""}

        def ollama():
            hay, vivos = _json(prov.INFO["ollama"]["url"] + "/api/tags").get("models", []), []
            try:
                vivos = [m["name"] for m in _json(prov.INFO["ollama"]["url"] + "/api/ps").get("models", [])]
            except (OSError, ValueError, KeyError):
                pass
            d["ollama"] = [{"nombre": m["name"], "bytes": m.get("size"), "cuantizacion": (m.get("details") or {}).get("quantization_level"), "cargado": m["name"] in vivos} for m in hay]

        def lm():
            d["lmstudio"] = [{"nombre": m["id"], "bytes": None, "cuantizacion": None, "cargado": None} for m in _json(LM + "/v1/models").get("data", [])]

        def abierta():
            d["abierta"] = local._abierta()

        def probar(f, direccion):
            try:
                u = urlsplit(direccion)  # Windows tarda 2 s en decir que un puerto de este PC está cerrado; abierto contesta al instante
                socket.create_connection((u.hostname, u.port or 80), .3).close()
                f()
            except (OSError, ValueError, KeyError, TypeError, AttributeError, local.NoPuede):
                pass  # no responde: se queda en None, que no es lo mismo que «no tiene modelos»
        hilos = [threading.Thread(target=probar, args=x, daemon=True) for x in ((ollama, prov.INFO["ollama"]["url"]), (lm, LM), (abierta, f"http://127.0.0.1:{local.PUERTO}"))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(3)
        _red.update(ts=time.time(), datos=d)
        return d


def _ollama_instalado():
    return bool(shutil.which("ollama") or WIN and (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe").is_file())


def modelos(buscar=False):
    """Registro de modelos locales. Instalado, configurado, cargado y usado son cosas distintas."""
    s = _servicios(buscar)
    lista, error = _en_disco()
    unicos = {}
    for m in lista:
        a = m.pop("_archivos")
        unicos.update(a if m["clase"] == "conversación" else {})
    fuentes = [{"nombre": "IA de este PC", "responde": local.viva() or bool(s["abierta"]), "detalle": error or f"{sum(m['instalado'] and m['clase'] == 'conversación' for m in lista)} modelos en {local.carpeta() / 'modelo'}"}]
    for k, nombre in (("ollama", "Ollama"), ("lmstudio", "LM Studio")):
        hay = s[k]
        falta = "no está instalado en este PC" if k == "ollama" and not _ollama_instalado() else "no responde: está cerrado o no está instalado, así que no sé si tiene modelos"
        fuentes.append({"nombre": nombre, "responde": hay is not None, "detalle": falta if hay is None else f"{len(hay)} modelos"})
        for m in hay or []:
            usado = USADOS.get(("ollama", m["nombre"])) if k == "ollama" else None
            lista.append({**m, "origen": nombre, "clase": "conversación", "papel": None, "instalado": True, "incompleto": None, "partes": 1, "contexto": None, "sin_contexto": f"{nombre} no lo informa en su lista",
                          "configurado": k == "ollama" and prov.modelo("ollama") == m["nombre"], "usado": usado})
    for p, i in prov.INFO.items():
        if i.get("propio") and i["tipo"] == "local":
            lista.append({"nombre": prov.modelo(p), "origen": i["nombre"], "clase": "conversación", "papel": None, "instalado": None, "incompleto": None, "bytes": None, "partes": None, "cuantizacion": None, "contexto": None,
                          "sin_contexto": "lo sirve un programa que añadiste tú y no lo informa", "configurado": True, "cargado": None, "usado": USADOS.get((p, prov.modelo(p)))})
    return {"lista": lista, "fuentes": fuentes, "disco": sum(unicos.values()), "buscado": _red["ts"]}


def _gb(b):
    return "tamaño desconocido" if b is None else f"{b / 1e9:.1f} GB".replace(".", ",")


# ---------- capacidades ----------
def _actividad():
    """Último resultado real de cada herramienta, según el registro."""
    out = {}
    for a in memoria.actividad(600):
        if a["estado"] in ("hecha", "falló"):
            out.setdefault(a["herramienta"], a)
    return out


def _cap(nombre, *, implementada=True, configurada=True, autorizada=True, disponible=True, motivo="", prueba=None):
    """prueba: True funcionó, False falló la última vez, None nadie lo ha comprobado todavía."""
    ok = implementada and configurada and autorizada and disponible
    estado = "no implementada" if not implementada else "sin configurar" if not configurada else "sin permiso" if not autorizada else "no disponible" if not disponible else \
        {True: "funcionando", False: "con fallos", None: "pendiente de validar"}[prueba]
    return {"nombre": nombre, "implementada": implementada, "configurada": configurada if implementada else None, "autorizada": autorizada if implementada else None,
            "disponible": ok, "estado": estado, "motivo": motivo if not ok or prueba is not True else ""}


def capacidades():
    from . import automatizaciones, noche, tresd, voz
    c, act, out = config(), _actividad(), []
    parada = "la parada de emergencia está activa" if c["parada"] else ""

    def prueba(*ts):
        a = max((act[t] for t in ts if t in act), key=lambda a: a["ts"], default=None)
        return (None, "nadie la ha usado todavía en este registro") if a is None else (a["estado"] == "hecha", "" if a["estado"] == "hecha" else "la última vez falló: " + str(a["resultado"])[:140])

    def acciones(nombre, *ts, **k):
        ok, porque = prueba(*ts)
        out.append(_cap(nombre, **{"autorizada": not parada, "prueba": ok, **k, "motivo": k.get("motivo") or parada or porque}))

    p, motivo = siguiente()
    out.append(_cap("Conversar con un modelo de IA", disponible=bool(p), prueba=True if "" in ULTIMA else None, motivo="aún no ha respondido ninguno desde que arranqué" if p else motivo))
    actua = prov.candidatos(4000, True)
    out.append(_cap("Que el modelo use herramientas", disponible=bool(actua) and not local.libre(), autorizada=not parada, prueba=True if any(a["origen"] in {i["nombre"] for i in prov.INFO.values()} and a["estado"] == "hecha" for a in act.values()) else None,
                    motivo=parada or ("en IA sin restricciones solo se conversa" if local.libre() else "" if actua else "no hay disponible ningún modelo que sepa usarlas")))
    ok, porque = prov.disponible("qwen_libre")
    out.append(_cap("IA sin restricciones", disponible=ok, motivo=porque, prueba=True if any(k[0] == "qwen_libre" for k in USADOS) else None))
    acciones("Controlar el PC: programas, volumen, ventanas y apagado", "open_app", "open_url", "media", "ventanas", "power", "lock_pc", "cerrar_programa", "screenshot", disponible=WIN, motivo="" if WIN else "solo funciona en Windows")
    acciones("Archivos y carpetas", "organize_folder", "undo_organize", "open_folder", "listar_archivos", "leer_archivo", "escribir_archivo", "find_files")
    acciones("Consultar internet: web, Wikipedia y clima", "leer_web", "wikipedia", "weather")
    acciones("Memoria, notas y recordatorios", "remember", "recall", "add_note", "list_notes", "add_reminder", "list_reminders")
    acciones("Agentes, objetivos y tareas", "delegar", "crear_objetivo", "estado_objetivos", disponible=bool(actua), motivo="" if actua else "necesitan un modelo que use herramientas y no hay ninguno disponible")
    n = sum(bool(r.get("activa")) for r in automatizaciones.todas())
    out.append(_cap("Automatizaciones", configurada=n > 0, autorizada=not c.get("automatizaciones_pausadas") and not parada, motivo=parada or ("están pausadas" if c.get("automatizaciones_pausadas") else "no hay ninguna regla activa" if not n else f"{n} activas; mira en Actividad si han saltado")))
    out.append(_cap("Turno de noche", configurada=bool(noche.limites().get("activo") or noche.abierto()), prueba=True if noche.abierto() else None, motivo="no está programado" if not noche.abierto() else ""))
    v = voz.estado()
    out.append(_cap("Entender tu voz en este PC", configurada=v["listo"], motivo="falta el motor de voz" if not v["programa"] else "falta descargar el modelo de voz" if not v["modelo"] else "instalada; el micrófono solo se comprueba al hablar"))
    acciones("Manejar el TV Box", "tv_control", "tv_poner", "tv_buscar", "tv_estado", "tv_video", configurada=bool(c["tv"].get("serie")), motivo="" if c["tv"].get("serie") else "no hay ningún TV Box emparejado")
    b = bool(tresd.blender())
    acciones("Crear modelos 3D", "modelar_3d", configurada=b, disponible=prov.disponible("qwen")[0], motivo="falta Blender" if not b else "" if prov.disponible("qwen")[0] else "IA de este PC: " + prov.disponible("qwen")[1])
    for m in modulos.MODULOS.values():
        e = m.estado()
        out.append(_cap("Módulo " + m.m["nombre"], configurada=m.activo() or m.vivo(), disponible=e in ("conectado", "en la tele"), prueba=True if e in ("conectado", "en la tele") else None, motivo=m.error or ("está apagado" if e == "apagado" else e)))
    d = desarrollador()
    acciones("Modo desarrollador", *(n for n in act if n.startswith("dev_")), implementada=d["existe"], configurada=d["activo"], motivo="" if d["activo"] else d["motivo"])
    ojo, (ve, porque) = bool(local.proyector()), vision.disponible()
    from . import estudio
    fo = estudio.estado_fooocus()
    acciones("Editar imágenes con Fooocus: quitar, cambiar, añadir, fondos y edición manual", "imagen_editar", configurada=fo["ok"], disponible=fo["ok"], motivo="" if fo["ok"] else fo["texto"])
    acciones("Analizar imágenes", "analizar_imagen", "mirar_pantalla", configurada=ojo, disponible=ve, motivo="" if ve else porque)
    aur = auriculares.vista()["lista"]
    con = any(a["bateria"] is not None for a in aur)
    acciones("Batería de los auriculares", "bateria_auriculares", disponible=con, prueba=True if con else None, motivo="" if con else aur[0]["motivo"] if aur else "no hay auriculares inalámbricos conectados")
    acciones("YouTube Music", "youtube_music", disponible=musica.disponible(), motivo="" if musica.disponible() else "la aplicación ULTRON PRIME no está abierta")
    m = movil.vista()
    out.append(_cap("Controlarme desde el celular", configurada=m["activo"] and bool(m["dispositivos"]), disponible=bool(m["url"]), prueba=True if any(d["visto"] for d in m["dispositivos"]) else None,
                    motivo="está apagado; se activa en Dispositivos" if not m["activo"] else "no hay ningún celular emparejado" if not m["dispositivos"] else "" if m["url"] else "la aplicación no está abierta o no hay red de casa"))
    out.append(_cap("Generar imágenes", implementada=False, motivo="no hay ningún generador conectado a ULTRON"))
    return out


GRUPOS = [("Image Studio", r"^imagen_"), ("autoconocimiento", r"^mis?_"), ("PC y programas", r"system|open_|media$|ventanas|screenshot|imagen|pantalla|youtube|bateria|voz_|lock|power|procesos|cerrar_prog|diagnostico|web_search|contexto"), ("archivos", r"folder|organize|archivo|find_files"), ("notas, recordatorios y memoria", r"note|reminder|remember|recall|memory|forget|resumen"),
          ("internet", r"weather|wiki|leer_web"), ("TV Box", r"^tv_"), ("CyberHUD", r"^cyberhud"), ("League", r"^lol_"), ("mensajería", r"^mensajes"), ("agentes y automatización", r"delegar|objetivo|automatiz|noche"),
          ("IA y 3D", r"^ia_|3d"), ("modo desarrollador", r"^dev_|desarroll|abrir_proyecto"), ("mejora del propio código", r"mejora|analizar_ultron"), ("modos, módulos y avisos", r"modo_|perfil|modulo|^avisar$"), ("autoconocimiento", r"^mi_|^mis_")]


def herramientas():
    from . import cerebro
    out = []
    for n, t in cerebro.catalogo().items():
        out.append({"id": n, "texto": t["esquema"]["description"], "grupo": next((g for g, r in GRUPOS if re.search(r, n)), "otras"), "lectura": bool(t.get("lectura")), "solo_usuario": bool(t["solo_usuario"]), "modulo": t.get("modulo")})
    return out


# ---------- modos, configuración y salud ----------
def desarrollador():
    if util.find_spec(__package__ + ".dev") is None:
        return {"existe": False, "activo": False, "motivo": "todavía no existe en esta versión"}
    from . import dev
    a = dev.ajustes()
    return {"existe": True, "activo": bool(a["activo"]), "motivo": "" if a["activo"] else "está desactivado: di «activa el modo desarrollador»"}


def modos():
    c, d = config(), desarrollador()
    return {"conversacion": "IA sin restricciones" if local.libre() else "IA normal", "perfil": avisos.perfil()["nombre"], "perfiles": [v["nombre"] for v in avisos.PERFILES.values()], "ia": c["modo"], "turbo": bool(c["turbo"]), "parada": bool(c["parada"]),
            "desarrollador": d["activo"] if d["existe"] else None, "sin_desarrollador": None if d["existe"] else d["motivo"]}


def proveedores():
    """Sin claves: solo si hay una guardada."""
    return [{"id": p["id"], "nombre": p["nombre"], "tipo": p["tipo"], "modelo": nombre_modelo(p["id"]) or None, "disponible": p["ok"], "motivo": p["motivo"], "en_modo": p["en_uso"] or p["id"] == "qwen_libre" and local.libre(), "herramientas": p["herramientas"],
             "usado": next((u["ts"] for (q, _), u in sorted(USADOS.items(), key=lambda x: -x[1]["ts"]) if q == p["id"]), None), "medidas": p["medidas"]} for p in prov.estado()]


def salud():
    from . import herramientas as h
    s = h.stats()
    return {**s, "memoria_libre": _libre(), "fallos": sum(a["estado"] == "falló" and a["ts"] > time.time() - 3600 for a in memoria.actividad(200))}


def _libre():
    try:
        import psutil
        return psutil.virtual_memory().available
    except ImportError:
        return None


def agentes_y_modulos():
    from . import agentes
    v = agentes.vista()
    return {"agentes": [{k: a[k] for k in ("id", "nombre", "objetivo", "estado", "modelo", "propio")} for a in v["agentes"]],
            "modulos": [{"id": m.id, "nombre": m.m["nombre"], "activo": m.activo(), "estado": m.estado(), "error": m.error, "permisos": [{"texto": d["texto"], "si": m.permiso(k)} for k, d in m.m["permisos"].items()]} for m in modulos.MODULOS.values()]}


def vista(buscar=False):
    p, motivo = siguiente()
    return {"identidad": {"nombre": "ULTRON PRIME", "version": VERSION, "python": sys.version.split()[0], "carpeta": str(BASE)}, "ahora": ULTIMA.get(""),
            "siguiente": {"proveedor": p and prov.INFO[p]["nombre"], "modelo": p and nombre_modelo(p), "motivo": motivo}, "modelos": modelos(buscar), "proveedores": proveedores(), "modos": modos(),
            "capacidades": capacidades(), "herramientas": herramientas(), **agentes_y_modulos(), "salud": salud(), "ts": time.time()}


# ---------- respuestas ----------
def _y(l):
    l = [x for x in l if x]
    return l[0] if len(l) == 1 else ", ".join(l[:-1]) + " y " + l[-1] if l else ""


def _hace(ts):
    s = int(time.time() - ts)
    return "hace un momento" if s < 60 else f"hace {s // 60} min" if s < 3600 else f"hace {s // 3600} h"


def _describe(m):
    datos = [m["papel"] and f"modelo {m['papel']}", _gb(m["bytes"]), m["cuantizacion"] and f"cuantización {m['cuantizacion']}", "cargado ahora" if m["cargado"] else None]
    return f"{m['nombre']} ({', '.join(x for x in datos if x)})"


def r_cuantos():
    d = modelos()
    si = [m for m in d["lista"] if m["clase"] == "conversación" and m["instalado"]]
    mal, otros = [m for m in d["lista"] if m["incompleto"]], [m for m in d["lista"] if m["clase"] != "conversación" and m["instalado"]]
    t = f"Tienes {len(si)} modelo{'s' * (len(si) != 1)} de IA local{'es' * (len(si) != 1)} instalado{'s' * (len(si) != 1)}: {_y([_describe(m) for m in si])}." if si else "No encuentro ningún modelo de IA local completo."
    if len(si) > 1 and si[0]["bytes"] and len({m["bytes"] for m in si}) == 1:
        t += " Pesan lo mismo."
    if si and d["disco"]:
        t += f" En el disco ocupan {_gb(d['disco'])} en total" + (", porque comparten archivos." if d["disco"] < sum(m["bytes"] or 0 for m in d["lista"] if m["origen"] == "IA de este PC" and m["clase"] == "conversación") else ".")
    for m in mal:
        t += f" {m['nombre']} está incompleto: {m['incompleto']}."
    if otros:
        t += f" Aparte está {_y([m['nombre'] for m in otros])}, un complemento de visión que ULTRON no usa."
    return t + "".join(f" {f['nombre']} {f['detalle']}." for f in d["fuentes"] if not f["responde"] and (f["nombre"] != "IA de este PC" or not si))


def r_nombres():
    si = [m for m in modelos()["lista"] if m["clase"] == "conversación"]
    return "Se llaman " + _y([m["nombre"] + f" ({m['papel'] or m['origen']}{', incompleto' if m['incompleto'] else ''})" for m in si]) + "." if si else r_cuantos()


def r_buscar():
    modelos(True)
    return "Volví a mirar. " + r_cuantos()


def r_modelo():
    u, (p, motivo) = ULTIMA.get(""), siguiente()
    t = "Esta respuesta sale de una lectura directa del estado, sin modelo. "
    if u:
        t += f"El último mensaje con IA de esta conversación lo respondió {u['modelo'] or 'un modelo sin identificar'}, de {u['nombre']}, {_hace(u['ts'])}."
        t += " El servidor no informó de qué modelo exacto usó." if not u["servidor"] else f" El servidor lo identificó como {u['servidor']}." if u["servidor"] != u["modelo"] else " El propio servidor lo confirmó."
    else:
        t += "Desde que arranqué, ningún modelo ha respondido todavía en esta conversación."
    if not p:
        return t + f" Ahora no hay ninguno disponible: {motivo}."
    igual = u and (u["proveedor"], u["modelo"]) == (p, nombre_modelo(p))
    return t + (" El siguiente mensaje lo atendería el mismo." if igual else f" El siguiente lo atendería {nombre_modelo(p)}, de {prov.INFO[p]['nombre']}.")


def r_proveedor():
    u, (p, motivo) = ULTIMA.get(""), siguiente()
    t = f"{prov.INFO[p]['nombre']}, {_tipo(p)}, es el proveedor que atiende ahora la conversación." if p else f"Ahora no hay ningún proveedor disponible: {motivo}."
    if u and u["proveedor"] != p:
        t += f" El último mensaje lo respondió {u['nombre']}."
    elif not u and p:
        t += " Todavía no ha respondido nada desde que arranqué."
    faltan = [x["nombre"] for x in prov.estado() if x["motivo"] == "falta la clave"]
    return t + (f" {_y(faltan)} no se {'usan' if len(faltan) > 1 else 'usa'} porque falta su clave; eso no afecta a los modelos locales." if faltan else "")


def r_usa(x):
    ids = {"ollama": "ollama", "gemini": "gemini", "google": "gemini", "groq": "groq", "claude": "claude", "qwen": "qwen", "ia local": "qwen", "ia de este pc": "qwen"}
    p, u = ids.get(x) or next((k for k, i in prov.INFO.items() if plain(i["nombre"]) == x), None), ULTIMA.get("")
    if not p:
        f = next(f for f in modelos()["fuentes"] if f["nombre"] == "LM Studio")
        return "No. LM Studio " + (f"responde con {f['detalle']}, pero ULTRON no lo usa si no lo añades en IA y proveedores." if f["responde"] else f["detalle"] + ".")
    ahora, quienes = siguiente()[0], {"qwen", "qwen_libre"} if p == "qwen" else {p}
    n = prov.INFO[p]["nombre"]
    if ahora in quienes:
        return f"Sí. {prov.INFO[ahora]['nombre']} atiende la conversación con {nombre_modelo(ahora)}" + (f" y respondió {_hace(u['ts'])}." if u and u["proveedor"] == ahora else ", aunque todavía no ha respondido nada desde que arranqué.")
    ok, motivo = prov.disponible(p)
    porque = next(f["detalle"] for f in modelos()["fuentes"] if f["nombre"] == "Ollama") if p == "ollama" and not ok else motivo
    return f"No. {n}: {'está disponible, pero ahora no le toca' if ok else porque}." + (f" Atiende {prov.INFO[ahora]['nombre']}." if ahora else "") + (f" El último mensaje sí lo respondió {n}." if u and u["proveedor"] in quienes else "")


PERMISOS = "Quitar restricciones cambia lo que el modelo acepta conversar, no los permisos: las confirmaciones y los límites de ULTRON siguen igual."


def r_libre():
    ok, motivo = prov.disponible("qwen_libre")
    if local.libre():
        return f"Sí, estamos en IA sin restricciones, con {nombre_modelo('qwen_libre')}" + (f" ({motivo})" if ok else f", pero ahora no puede responder: {motivo}") + ". En este modo solo converso; las acciones solo salen de tus órdenes directas. " + PERMISOS
    return f"No, estamos en IA normal. La IA sin restricciones {f'{motivo}; para cambiar, di «usa la IA sin restricciones»' if ok else motivo}."


def r_diferencia():
    a, b = nombre_modelo("qwen"), nombre_modelo("qwen_libre")
    n = _y([prov.INFO[p]["nombre"] for p in prov.MODOS.get(config()["modo"], [])])
    return (f"La IA normal puede usar herramientas y elige entre {n}, según el modo {config()['modo']}; en este PC usa {a}. "
            f"La IA sin restricciones usa solo {b}, en este PC: rechaza menos temas, pero {'no tiene herramientas y no hace acciones' if not prov.con_herramientas('qwen_libre') else 'solo conversa'}, y si falla no paso a otro proveedor sin avisarte. "
            f"{PERMISOS} Los agentes usan siempre la normal. Ahora estás en {modos()['conversacion']}.")


def r_agentes():
    ags = agentes_y_modulos()["agentes"]
    return f"Tengo {len(ags)} agentes: " + _y([f"{a['nombre']} ({a['estado'].lower()})" for a in ags]) + "." + ("" if any(a["estado"] != "Desconectado" for a in ags) else " Están desconectados porque no hay un modelo disponible que use herramientas.")


def r_herramientas():
    hs, por = herramientas(), {}
    for h in hs:
        por[h["grupo"]] = por.get(h["grupo"], 0) + 1
    return f"Tengo {len(hs)} herramientas: " + _y([f"{g} ({n})" for g, n in por.items()]) + f". {sum(h['solo_usuario'] for h in hs)} solo se ejecutan si me lo ordenas tú." + \
        (" Ahora estás en IA sin restricciones, así que el modelo no puede usar ninguna; tus órdenes directas sí funcionan." if local.libre() else "") + ("" if desarrollador()["activo"] or "modo desarrollador" not in por else " Las de desarrollo necesitan activar antes su modo.") + (" La parada de emergencia las bloquea todas." if config()["parada"] else "")


def r_modulo(x):
    m = modulos.MODULOS.get("league" if "league" in x or "puente" in x else "cyberhud" if "hud" in x else "overlay")
    if m is None:
        return "Ese módulo no está instalado."
    e, n = m.estado(), m.m["nombre"]
    if e in ("conectado", "en la tele"):
        return f"Sí, {n} está {e}."
    ayuda = m.vista().get("ayuda") or ""
    return f"No. {n} está {'apagado' if e == 'apagado' else 'en marcha, pero ' + e}." + (f" Último error: {m.error}." if m.error else "") + (f" {ayuda}" if ayuda else f" Di «conecta {n}» para encenderlo." if e == "apagado" else "")


def r_desconectadas():
    return "Ahora no están disponibles: " + "; ".join(f"{c['nombre']} ({c['motivo'] or c['estado']})" for c in capacidades() if not c["disponible"]) + "."


def r_capacidades():
    cs = capacidades()
    grupo = lambda *e: "; ".join([c["nombre"][0].lower() + c["nombre"][1:] if c["nombre"][1].islower() else c["nombre"] for c in cs if c["estado"] in e])
    return " ".join(t + x + "." for t, x in (("Comprobado y funcionando: ", grupo("funcionando")), ("Disponible, pero sin validar: ", grupo("pendiente de validar")), ("Con fallos la última vez: ", grupo("con fallos")),
                                             ("No disponible ahora: ", grupo("sin configurar", "sin permiso", "no disponible")), ("No existe en ULTRON: ", grupo("no implementada"))) if x)


def r_imagenes():
    c = next(c for c in capacidades() if c["nombre"] == "Analizar imágenes")
    if not c["disponible"]:
        return f"Sé hacerlo, pero ahora no puedo: {c['motivo']}."
    return "Sí, con la IA de este PC; la imagen no sale de aquí. Adjúntala en el chat, pégala con Ctrl+V o di «mira mi pantalla». Puede equivocarse, sobre todo con letra pequeña."


def r_modo():
    m = modos()
    return (f"Conversación: {m['conversacion']}. Perfil: {m['perfil']}. Proveedores: modo {m['ia']}. Turbo {'activado' if m['turbo'] else 'desactivado'}. "
            f"Modo desarrollador: {m['sin_desarrollador'] or ('activado' if m['desarrollador'] else 'desactivado')}." + (" La parada de emergencia está activa." if m["parada"] else ""))


def r_proveedores():
    return "Proveedores: " + "; ".join(f"{p['nombre']}, {'disponible' if p['disponible'] else p['motivo']}" for p in proveedores()) + "."


def r_identidad():
    p, motivo = siguiente()
    return f"Soy ULTRON PRIME {VERSION}, tu asistente en este PC. ULTRON es el programa; el modelo que piensa se puede cambiar. " + (f"Ahora atendería {nombre_modelo(p)}, de {prov.INFO[p]['nombre']}." if p else f"Ahora no hay ningún modelo disponible: {motivo}.")


def resumen():
    """Lo justo para un modelo que no puede consultar herramientas."""
    return "\n".join((r_cuantos(), r_proveedor(), r_modo(), r_agentes(), r_herramientas(), "Módulos: " + "; ".join(f"{m.m['nombre']}, {m.estado()}" for m in modulos.MODULOS.values()) + ".", r_capacidades()))


def pertinente(texto):
    """Si no queda ningún modelo para entender la pregunta, al menos los datos que la tocan."""
    datos = _datos(plain(texto)) if SOBRE_MI.search(plain(texto)) else ""
    return f" Lo que sí puedo leer de mi estado:{datos}" if datos else ""


def _datos(q):
    por = ((r"modelo|\bia\b|inteligencia", r_cuantos), (r"proveedor|groq|gemini|claude|ollama|por detras", r_proveedor), (r"\bmodos?\b|perfil|configura|restriccion", r_modo), (r"agente", r_agentes), (r"herramienta", r_herramientas),
           (r"modulo|league|overlay|cyberhud", lambda: "Módulos: " + _y([f"{m.m['nombre']} ({m.estado()})" for m in modulos.MODULOS.values()]) + "."), (r"capacid|funcion|desconect", r_capacidades), (r"eres|version", r_identidad))
    return "".join(" " + f() for r, f in por if re.search(r, q))


# ---------- preguntas directas: sin modelo ----------
YA = r"(?: (?:ahora|ahora mismo|actualmente|en este momento|hoy|disponibles?|instalad[oa]s?|activ[oa]s?|descargad[oa]s?|configurad[oa]s?|conectad[oa]s?|en (?:este|mi|el) pc|en total))*"
IA = r"(?:ia|inteligencia artificial)"
LOCALES = rf"modelos (?:(?:de )?{IA} )?(?:locales|de {IA}|instalados|descargados)(?: de {IA})?"
USAR = r"(?:estas (?:usando|utilizando|ejecutando)|usas|utilizas|se esta usando)"
MOD = r"(?:el )?(league bridge|puente(?: de league)?|whatsapp overlay|overlay|c[iy]ber ?hud)"
ON = r"(?:conectad[oa]|activ[oa]|activad[oa]|encendid[oa]|funcionando|en marcha|abiert[oa])"
PREGUNTAS = [(re.compile(p), tema, f) for p, tema, f in [
    (rf"(?:cuantos|que|cuales) (?:son )?(?:los |mis )?(?:{LOCALES}(?: (?:tengo|hay|tienes))?|modelos (?:tengo|tienes|hay) (?:instalados|descargados|locales)){YA}|(?:lista |muestrame )?(?:los |mis ){LOCALES}{YA}", "modelos", lambda m: r_cuantos()),
    (rf"(?:cuales son )?los nombres de (?:los |mis ){LOCALES}{YA}|como se llaman (?:los |mis ){LOCALES}{YA}", "modelos", lambda m: r_nombres()),
    (r"(?:cuales son |dime |y )?sus nombres|como se llaman", "modelos?", lambda m: r_nombres()),
    (rf"(?:vuelve a (?:buscar|explorar|revisar)|explora|busca|revisa|actualiza) (?:los |mis )?{LOCALES}{YA}", "modelos", lambda m: r_buscar()),
    (rf"(?:que|cual) (?:modelo|{IA})(?: de {IA})? (?:eres|{USAR}|(?:me )?(?:esta|estas) (?:respondiendo|contestando|atendiendo)(?:me)?|(?:me )?(?:responde|atiende|contesta)|esta (?:activo|cargado))(?: (?:a )?(?:esta conversacion|este chat|esto))?{YA}|cual es tu modelo(?: de {IA})?{YA}|con que (?:modelo|{IA}) (?:estoy hablando|hablo){YA}", "modelo", lambda m: r_modelo()),
    (rf"(?:que|cual) proveedor(?: de {IA})? (?:{USAR}|(?:me )?(?:esta|estas) (?:respondiendo|contestando|atendiendo)|(?:me )?(?:responde|atiende)|esta activo){YA}|cual es tu proveedor(?: de {IA})?{YA}", "proveedor", lambda m: r_proveedor()),
    (rf"(?:que|cuales|cuantos) proveedores(?: de {IA})? (?:tienes|tengo|hay|estan){YA}", "proveedores", lambda m: r_proveedores()),
    (rf"(?:{USAR}|estas conectado a) (?:la )?(ollama|gemini|google|groq|claude|qwen|lm studio|{IA} local|ia de este pc){YA}", "proveedor", lambda m: r_usa(m[1].replace("inteligencia artificial", "ia"))),
    (rf"(?:estamos|estas|estoy) (?:en|usando|hablando con) (?:el modo |modo )?(?:la )?(?:{IA} )?(?:sin restricciones|libre){YA}|esta (?:activad[oa]|activ[oa]|puest[oa]) (?:la |el modo )?(?:{IA} )?sin restricciones", "modo", lambda m: r_libre()),
    (rf"(?:que|cual es la) diferencia(?:s)? (?:hay )?entre (?:(?:mis|los|tus) (?:dos )?modos(?: de {IA})?|(?:la )?{IA} normal y (?:la )?(?:{IA} )?sin restricciones)|en que se diferencian (?:mis|los|tus) (?:dos )?modos de {IA}", "modo", lambda m: r_diferencia()),
    (rf"(?:en )?que (?:modo|perfil|modos|perfiles)(?: de {IA})? (?:estas|estamos|estoy|esta|estan|tienes|tengo){YA}", "modo", lambda m: r_modo()),
    (rf"(?:que|cuales|cuantos) (?:son )?(?:tus |los |mis )?agentes(?: (?:tienes|tengo|hay|estan))?{YA}", "agentes", lambda m: r_agentes()),
    (rf"(?:que|cuales|cuantas) (?:son )?(?:tus |las )?herramientas(?: (?:puedes (?:usar|utilizar)|tienes|usas|utilizas|hay))?{YA}", "herramientas", lambda m: r_herramientas()),
    (rf"(?:esta|sigue) {ON} {MOD}{YA}|(?:esta|sigue) {MOD} {ON}{YA}|{MOD} (?:esta|sigue) {ON}{YA}", "modulo", lambda m: r_modulo(m[1] or m[2] or m[3])),
    (rf"que (?:funciones|capacidades|cosas|partes)?(?: ?(?:tienes|tengo|hay|estan))?{YA} ?(?:desconectad[oa]s?|desactivad[oa]s?|apagad[oa]s?|no disponibles|sin conectar|sin configurar){YA}|que no puedes hacer{YA}|que (?:funciones )?no (?:te )?funcionan?{YA}", "funciones", lambda m: r_desconectadas()),
    (rf"que (?:puedes|sabes) hacer{YA}|cuales son tus (?:capacidades|funciones){YA}|que (?:capacidades|funciones) tienes{YA}", "funciones", lambda m: r_capacidades()),
    (r"(?:(?:puedes|sabes) )?(?:analizar|entender|interpretar) (?:imagenes|fotos|una imagen|una foto)|(?:(?:puedes|sabes) )?ver imagenes|sabes ver fotos", "funciones", lambda m: r_imagenes()),
    (r"quien eres(?: tu)?|que eres(?: tu)?|que version (?:eres|tienes)", "identidad", lambda m: r_identidad()),
]]
# para añadir herramientas y contexto cuando la pregunta trata de ULTRON aunque no sea una de las de arriba
SOBRE_MI = re.compile(rf"\b(?:tu|tus|eres|estas usando|usas|utilizas|tienes|puedes|ultron|sabes hacer)\b.*\b(?:model|{IA}\b|proveedor|herramient|agente|modulo|modo|perfil|configura|capacid|funcion|version|ollama|gemini|groq|claude|qwen|lm studio)|"
                      rf"\b(?:model\w*|{IA}) (?:\w+ )?(?:local|instalad|sin restric)|\bmis (?:\w+ )?(?:modelos (?!3d)|agentes|modulos|modos)|\b(?:que|cual|quien)\b.*\b(?:model\w*|{IA}|proveedor)\b.*\b(?:respond|contest|atiend|atendiendo|habl|detras|cerebro|usas|usando|utiliz)|"
                      r"\b(?:agente|modulo|modelo|herramienta|modo|funcion)\w* tuy[oa]s?\b|\bmodulos? (?:hay|estan?)\b|\b(?:league bridge|overlay|cyberhud)\b|\b(?:quien|que) eres\b|\b(?:desconectad|sin configurar|autoconoc)")


def _una(q):
    for patron, tema, f in PREGUNTAS:
        if m := patron.fullmatch(q):
            if tema.endswith("?") and not (TEMA["tema"] == tema[:-1] and time.time() - TEMA["ts"] < 600):
                return None  # «¿cómo se llaman?» solo es sobre modelos si se acaba de hablar de ellos
            return tema.rstrip("?"), f, m
    return None


def responder(texto):
    """Respuesta a una pregunta sobre ULTRON leyendo su estado, o None si la frase no es exactamente eso."""
    q = plain(texto)
    if len(q) > 220:
        return None
    trozos = [q2 for x in re.split(r"[?¿!¡.;,:\n]+| y (?=(?:que|cual|cuales|cuantos|cuantas|como|esta|estamos|estas) )", q) if (q2 := re.sub(r"\s+", " ", re.sub(r"^(?:(?:y|oye|dime|ultron|tron|entonces|pero) )+(?!sus)", "", x.strip()))) and q2 not in ("y", "oye", "dime", "ultron", "tron")]
    dichas, vistas = [], []
    for t in trozos:
        r = _una(t)
        if not r:
            TEMA["tema"] = ""
            return None
        TEMA.update(tema=r[0], ts=time.time())
        dichas.append((r[1], r[2]))
    for f, m in dichas:
        try:
            t = f(m)
        except Exception as e:  # se dice qué falló; nunca se inventa el dato
            t = f"No pude consultar esa parte de mi estado: {type(e).__name__}: {e}."
        if t not in vistas:
            vistas.append(t)
    if not vistas:
        return None
    memoria.guardar_turno(texto, " ".join(vistas), "local")  # así un modelo entiende la pregunta siguiente
    return " ".join(vistas)


# ---------- herramientas de lectura ----------
HERRAMIENTAS = ("mi_identidad", "mis_modelos", "mis_capacidades", "mis_agentes_y_modulos", "mi_configuracion")


def mi_identidad():
    return r_identidad() + " " + r_modelo().split("sin modelo. ")[-1] + " " + r_modo()


def mis_modelos(buscar=False):
    d = modelos(bool(buscar))
    f = lambda m: f"- {_describe(m)}, de {m['origen']}: " + ", ".join((("incompleto, " + m["incompleto"]) if m["incompleto"] else "instalado" if m["instalado"] else "instalación sin comprobar", "configurado" if m["configurado"] else "sin configurar",
        "sin usar desde que arranqué" if not m["usado"] else f"usado {m['usado']['veces']} veces", f"contexto {m['contexto']}" if m["contexto"] else f"contexto desconocido: {m['sin_contexto']}", m["clase"]))
    return "\n".join([f(m) for m in d["lista"]] + [f"{x['nombre']}: {x['detalle']}." for x in d["fuentes"]]) + "\n" + r_proveedores()


def mis_capacidades():
    return "\n".join(f"- {c['nombre']}: {c['estado']}" + (f" ({c['motivo']})" if c["motivo"] else "") for c in capacidades()) + "\n" + r_herramientas()


def mis_agentes_y_modulos():
    d = agentes_y_modulos()
    return "\n".join([f"- Agente {a['nombre']}: {a['estado']}. {a['objetivo']}" for a in d["agentes"]] + [f"- Módulo {m['nombre']}: {m['estado']}{', ' + m['error'] if m['error'] else ''}. Permisos dados: {_y([p['texto'] for p in m['permisos'] if p['si']]) or 'ninguno'}." for m in d["modulos"]])


def mi_configuracion():
    c, s = config(), salud()
    return (r_modo() + " " + r_diferencia() + f" Avisos por voz: {'sí' if c['avisos_voz'] else 'no'}. Límite diario de pago: {c['limite_premium_usd']} USD. Automatizaciones: {'pausadas' if c.get('automatizaciones_pausadas') else 'en marcha'}. "
            f"Equipo: CPU al {s['cpu']} %, memoria al {s['ram']} %, {s['free_gb']} GB libres en disco. Fallos en la última hora: {s['fallos']}.")
