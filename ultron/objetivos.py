"""Objetivos: el modelo propone un plan, ULTRON lo valida y crea tareas normales con dependencias. No razona ni ejecuta nada por su cuenta."""
import datetime as dt, hashlib, json, re, time
from . import agentes, avisos, bus, memoria, proveedores as prov
from .base import carpeta_trabajo

MAX_PASOS = 8
FINALES = ("terminado", "terminado con fallos", "falló", "cancelado")


def preparar():
    with memoria.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS objetivos(id INTEGER PRIMARY KEY, creado REAL, actualizado REAL, fin REAL, texto TEXT, estado TEXT, prioridad INTEGER DEFAULT 1,
                     noche INTEGER DEFAULT 0, privado INTEGER DEFAULT 0, intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0, error TEXT DEFAULT '', informe TEXT DEFAULT '')""")


def objetivo(id):
    with memoria.db() as c:
        f = c.execute("SELECT * FROM objetivos WHERE id=?", (id,)).fetchone()
    return dict(f) if f else None


def tareas(id):
    with memoria.db() as c:
        return [agentes._fila(f) for f in c.execute("SELECT * FROM tareas WHERE objetivo=? ORDER BY id", (id,))]


def listar(n=30):
    with memoria.db() as c:
        filas = [dict(f) for f in c.execute("SELECT * FROM objetivos ORDER BY id DESC LIMIT ?", (n,))]
        cuenta = {}
        for f in c.execute("SELECT objetivo, estado, COUNT(*) n FROM tareas WHERE objetivo IS NOT NULL GROUP BY objetivo, estado"):
            cuenta.setdefault(f["objetivo"], {})[f["estado"]] = f["n"]
    return [{**o, "tareas": cuenta.get(o["id"], {})} for o in filas]


def _cambiar(id, estado, detalle="", prioridad="baja", **c):
    c.update(estado=estado, actualizado=time.time())
    with memoria.db() as d:
        d.execute(f"UPDATE objetivos SET {','.join(k + '=?' for k in c)} WHERE id=?", (*c.values(), id))
    try:
        bus.publicar("agentes", "objetivo", {"objetivo": id, "titulo": objetivo(id)["texto"][:80], "a": estado, "detalle": detalle[:400]}, prioridad, f"objetivo:{id}")
    except bus.Rechazado:
        bus.tocar()
    agentes._despertar.set()


def crear(texto, prioridad=1, noche=False, privado=False):
    texto = str(texto).strip()[:4000]
    if not texto:
        raise ValueError("Falta el objetivo.")
    with memoria.db() as c:
        id = c.execute("INSERT INTO objetivos(creado,texto,estado,prioridad,noche,privado) VALUES(?,?,'planificando',?,?,?)",
                       (time.time(), texto, max(0, min(3, int(prioridad))), int(bool(noche)), int(bool(privado)))).lastrowid
    _cambiar(id, "planificando", "Objetivo recibido.")
    return id


# ---------- plan ----------
def validar(texto):
    """El plan del modelo es una propuesta: se comprueba entero antes de crear nada."""
    m = re.search(r"\{.*\}", texto, re.S)
    try:
        ps = json.loads(m[0])["pasos"]
    except (TypeError, ValueError, KeyError):
        raise ValueError("no es un JSON con «pasos»")
    if not isinstance(ps, list) or not 1 <= len(ps) <= MAX_PASOS:
        raise ValueError(f"debe tener entre 1 y {MAX_PASOS} pasos")
    out = []
    for i, p in enumerate(ps, 1):
        if not isinstance(p, dict) or p.get("agente") not in agentes.AGENTES:
            raise ValueError(f"el paso {i} no tiene un agente válido")
        if not str(p.get("encargo", "")).strip():
            raise ValueError(f"el paso {i} no tiene encargo")
        dep = p.get("depende") or []
        if not isinstance(dep, list) or not all(isinstance(d, int) and 1 <= d < i for d in dep):
            raise ValueError(f"el paso {i} solo puede depender de pasos anteriores")
        out.append({"titulo": str(p.get("titulo") or p["encargo"])[:100], "agente": p["agente"], "encargo": str(p["encargo"])[:4000], "depende": sorted(set(dep))})
    return out


def _pedir_plan(o):
    quienes = "\n".join(f"- {k}: {a['objetivo']} Herramientas: {', '.join(a['herramientas']) or 'ninguna'}." for k, a in agentes.AGENTES.items())
    sistema = ("Divides un objetivo en tareas para agentes. Responde solo con JSON: "
               '{"pasos":[{"titulo":"...","agente":"...","encargo":"...","depende":[1]}]}\n'
               f"Entre 1 y {MAX_PASOS} pasos; los menos posibles, uno si basta. «depende» lleva los números de los pasos anteriores cuyo resultado necesita. Cada encargo se entiende por sí solo: "
               "di qué entregar y con qué criterio se sabrá que está bien. No pidas nada que las herramientas del agente no permitan. Si el objetivo pide un entregable, el último paso lo escribe en un archivo.\n"
               f"Agentes:\n{quienes}\nFecha: {dt.date.today()}.")
    charla = [{"rol": "user", "texto": o["texto"]}]
    from . import noche
    lista = prov.candidatos(len(sistema) + len(o["texto"]), privado=bool(o["privado"]), sin_pago=bool(o["noche"]) and not noche.limites()["max_usd"])
    if not lista:
        return None
    for _ in (0, 1):  # si el plan no es válido, se le dice por qué y se repite una vez
        r = prov.pedir(lista[0], sistema, charla, origen="planificación", salida=2500)
        try:
            return validar(r["texto"])
        except ValueError as e:
            error = str(e)
            charla += [{"rol": "assistant", "texto": r["texto"][:3000] or "(vacío)"}, {"rol": "user", "texto": f"El plan no es válido: {error}. Corrígelo y responde solo con el JSON."}]
    raise ValueError(f"El plan no es válido: {error}")


def planificar_pendiente():
    from . import noche
    with memoria.db() as c:
        o = c.execute("SELECT * FROM objetivos WHERE estado='planificando' AND proximo<=? AND (noche=0 OR ?) ORDER BY prioridad DESC, id LIMIT 1", (time.time(), noche.abierto())).fetchone()
    if not o:
        return False
    o = dict(o)
    prov.HILO.cuenta = cuenta = {"consultas": 0, "tokens": 0, "usd": 0.0}
    try:
        plan = _pedir_plan(o)
        if plan is None:
            _cambiar(o["id"], "planificando", "Espera a que haya una IA disponible.", proximo=time.time() + 60, error="No hay una IA disponible ahora.")
            return False
    except (prov.Fallo, ValueError) as e:
        n = o["intentos"] + 1
        if n < agentes.MAX_INTENTOS:
            _cambiar(o["id"], "planificando", f"No pude planificar ({n}): {e}", intentos=n, proximo=time.time() + 20 * 3 ** (n - 1), error=str(e))
        else:
            _cambiar(o["id"], "falló", f"No pude planificar: {e}", "normal", intentos=n, error=str(e), fin=time.time())
            avisos.avisar("No pude planificar un objetivo", o["texto"][:100], "normal", "agentes")
        return True
    finally:
        prov.HILO.cuenta = None
        if o["noche"]:
            noche.sumar(cuenta)
    if objetivo(o["id"])["estado"] != "planificando":
        return True  # lo cancelaron mientras tanto
    ids = []
    for p in plan:
        ids.append(agentes.crear({**p, "depende": [ids[d - 1] for d in p["depende"]], "objetivo": o["id"], "prioridad": o["prioridad"], "noche": o["noche"], "privada": o["privado"]}))
    _cambiar(o["id"], "en curso", f"Plan de {len(ids)} {'tarea' if len(ids) == 1 else 'tareas'}.", error="")
    return True


# ---------- seguimiento ----------
def actualizar(id):
    """El estado del objetivo sale del de sus tareas; al acabar, escribe el informe."""
    o = objetivo(id) if id else None
    if not o or o["estado"] in ("cancelado", "planificando", "pausado"):
        return
    agentes.siguiente()  # propaga los bloqueos antes de contar
    ts = tareas(id)
    es = [t["estado"] for t in ts]
    if any(e in ("bandeja", "en espera", "pausada", "en curso", "en revisión", "por revisar", "por autorizar") for e in es):
        if o["estado"] in FINALES:
            _cambiar(id, "en curso", "Vuelve a estar en marcha.", fin=None)
        return
    nuevo = "terminado" if all(e == "terminada" for e in es) else "terminado con fallos"
    if o["estado"] in FINALES and o["estado"] == nuevo:
        return
    _cambiar(id, nuevo, f"{es.count('terminada')} de {len(es)} tareas completadas.", "normal", fin=time.time())
    f = informe(id)
    with memoria.db() as c:
        c.execute("UPDATE objetivos SET informe=? WHERE id=?", (f, id))
    avisos.avisar(f"Objetivo {nuevo}", o["texto"][:100], "normal", "agentes")


def control(id, accion):
    o = objetivo(int(id))
    if not o:
        raise ValueError("Ese objetivo no existe.")
    id = o["id"]
    if accion in ("pausar", "cancelar"):
        if o["estado"] in FINALES:
            raise ValueError(f"Ese objetivo ya está {o['estado']}.")
        _cambiar(id, "pausado" if accion == "pausar" else "cancelado", "Lo pausaste." if accion == "pausar" else "Lo cancelaste.", **({"fin": time.time()} if accion == "cancelar" else {}))
        for t in tareas(id):
            if accion == "cancelar" and t["estado"] in agentes.ABIERTAS:
                agentes.cancelar(t["id"])
            elif t["id"] == agentes.ACTUAL["id"]:
                agentes.cancelar(t["id"], "en espera")
        return f"Objetivo {id} {'pausado' if accion == 'pausar' else 'cancelado'}."
    ts = tareas(id)
    if accion == "reanudar":
        if o["estado"] != "pausado":
            raise ValueError("Ese objetivo no está pausado.")
        _cambiar(id, "en curso" if ts else "planificando", "Lo reanudaste.", proximo=0)
        return f"Objetivo {id} reanudado."
    if accion == "reintentar":
        if not ts:
            _cambiar(id, "planificando", "Pediste repetir el plan.", intentos=0, proximo=0, fin=None)
        else:
            _cambiar(id, "en curso", "Pediste repetir lo que falló.", fin=None)
            for t in ts:
                if t["estado"] in ("falló", "cancelada", "interrumpida"):
                    agentes.accion(t["id"], "reintentar")
        return f"Objetivo {id}: repito lo que faltó."
    raise ValueError("Acción desconocida.")


def huella(nombre):
    """Lo que hay de verdad en disco, no lo que diga el modelo."""
    p = carpeta_trabajo() / nombre
    if not p.is_file():
        return f"{nombre}: NO EXISTE"
    b = p.read_bytes()
    return f"{nombre}: {len(b)} bytes, sha256 {hashlib.sha256(b).hexdigest()[:16]}"


def informe(id):
    """Informe comprobable: sale del registro y del disco, sin pasar por el modelo."""
    o, ts = objetivo(id), tareas(id)
    h = lambda t: f"{dt.datetime.fromtimestamp(t):%d/%m/%Y %H:%M}" if t else "-"
    l = [f"# Objetivo {id}: {o['estado']}", "", o["texto"], "", f"Empezó: {h(o['creado'])}. Terminó: {h(o['fin'])}.",
         f"Consultas a la IA: {sum(t['consultas'] for t in ts)}. Tokens: {sum(t['tokens'] for t in ts)}. Coste estimado: {sum(t['usd'] for t in ts):.3f} dólares.", ""]
    for t in ts:
        l += [f"## {t['titulo']}", f"- Estado: {t['estado']}. Agente: {agentes.AGENTES.get(t['agente'], {}).get('nombre', t['agente'])}. IA: {t['proveedor'] or 'ninguna'}. Intentos: {t['intentos']}. Reanudaciones: {t['cortes']}. Tiempo: {t['segundos'] / 60:.1f} min.",
              "- Acciones registradas: " + (", ".join(f"{n}{'' if ok else ' (falló)'}" for n, _, ok, *_ in t["hechas"]) or "ninguna")]
        l += [f"- Archivo {huella(a)}" for a in agentes.archivos(t)]
        if t["evaluacion"]:
            l.append(f"- Revisión de la IA (opinión, no prueba): {t['evaluacion']}")
        if t["error"]:
            l.append(f"- Último error: {t['error']}")
        l += ["", (t["resultado"] or "Sin resultado.").strip(), ""]
    f = carpeta_trabajo() / "informes" / f"objetivo_{id}.md"
    f.parent.mkdir(exist_ok=True)
    f.write_text("\n".join(l), encoding="utf-8")
    return str(f.relative_to(carpeta_trabajo())).replace("\\", "/")


def resumen():
    vivos = [o for o in listar(20) if o["estado"] not in FINALES] or listar(1)
    if not vivos:
        return "No hay objetivos. Dime «objetivo: …» y lo reparto entre los agentes."
    out = []
    for o in vivos:
        n, hechas = sum(o["tareas"].values()), o["tareas"].get("terminada", 0)
        out.append(f"Objetivo {o['id']}, {o['estado']}: {o['texto'][:80]}." + (f" {hechas} de {n} tareas completadas." if n else "") + (f" {o['error']}" if o["error"] and o["estado"] != "terminado" else ""))
    return " ".join(out)
