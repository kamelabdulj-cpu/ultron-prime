"""Turno de noche: abre una ventana de trabajo con límites para las tareas marcadas, y deja un informe. No tiene agentes propios."""
import ctypes, datetime as dt, json, time
from . import agentes, avisos, bus, memoria, objetivos
from .base import WIN, carpeta_trabajo, config, set_config

DEFECTO = {"activo": False, "desde": "01:00", "hasta": "06:00", "max_minutos": 240, "max_consultas": 150, "max_usd": 0.0, "max_intentos": 3, "revisar": True,
           "permisos": {"escribir": True, "internet": True, "abrir": False, "programar": False}}
PERMISOS = {"escribir": ("escribir_archivo", "add_note", "remember", "add_reminder", "correct_memory", "cancel_reminder"),
            "internet": ("wikipedia", "leer_web", "weather"), "abrir": ("open_app", "open_url", "open_folder", "web_search"),
            "programar": ("dev_escribir", "dev_editar", "dev_carpeta", "dev_mover", "dev_borrar", "dev_ejecutar", "dev_pruebas", "dev_compilar", "dev_instalar", "dev_proceso", "dev_git")}
ACTUAL = {"id": None, "inicio": 0, "manual": False}


def preparar():
    with memoria.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS turnos(id INTEGER PRIMARY KEY, inicio REAL, fin REAL, motivo TEXT DEFAULT '', limites TEXT, consultas INTEGER DEFAULT 0,
                     tokens INTEGER DEFAULT 0, usd REAL DEFAULT 0, pruebas TEXT DEFAULT '', informe TEXT DEFAULT '')""")
        c.execute("UPDATE turnos SET fin=?, motivo='ULTRON se cerró durante el turno.' WHERE fin IS NULL", (time.time(),))


def limites():
    c = config().get("noche") or {}
    return {**DEFECTO, **c, "permisos": {**DEFECTO["permisos"], **c.get("permisos", {})}}


def configurar(d):
    c = limites()
    for k in ("desde", "hasta"):
        if k in d:
            time.strptime(d[k], "%H:%M")
            c[k] = d[k]
    for k, tope in (("max_minutos", 720), ("max_consultas", 2000), ("max_intentos", 5)):
        if k in d:
            c[k] = max(1, min(tope, int(d[k])))
    if "max_usd" in d:
        c["max_usd"] = max(0.0, min(50.0, float(d["max_usd"])))
    for k in ("activo", "revisar"):
        if k in d:
            c[k] = bool(d[k])
    c["permisos"] = {k: bool((d.get("permisos") or {}).get(k, v)) for k, v in c["permisos"].items()}
    set_config(noche=c)
    bus.tocar()


def filtrar(herramientas):
    fuera = {h for k, hs in PERMISOS.items() if not limites()["permisos"][k] for h in hs}
    return [h for h in herramientas if h not in fuera]


def abierto():
    return ACTUAL["id"] is not None


def _ventana(ahora):
    """Inicio de la ventana en la que estamos, o None."""
    l, h = limites(), f"{ahora:%H:%M}"
    a, b = l["desde"], l["hasta"]
    if not (a <= h < b if a < b else h >= a or h < b):
        return None
    ini = ahora.replace(hour=int(a[:2]), minute=int(a[3:]), second=0, microsecond=0)
    return ini if ini <= ahora else ini - dt.timedelta(days=1)


def turno(id):
    with memoria.db() as c:
        f = c.execute("SELECT * FROM turnos WHERE id=?", (id,)).fetchone()
    return {**dict(f), "limites": json.loads(f["limites"] or "{}")} if f else None


def listar(n=14):
    with memoria.db() as c:
        return [{**dict(f), "limites": json.loads(f["limites"] or "{}")} for f in c.execute("SELECT * FROM turnos ORDER BY id DESC LIMIT ?", (n,))]


def _gasto(cuenta=None):
    """Lo gastado en el turno, incluida la tarea que está en marcha."""
    t = turno(ACTUAL["id"]) or {"consultas": 0, "tokens": 0, "usd": 0}
    return {k: t[k] + (cuenta or {}).get(k, 0) for k in ("consultas", "tokens", "usd")}


def sumar(cuenta):
    if abierto():
        with memoria.db() as c:
            c.execute("UPDATE turnos SET consultas=consultas+?, tokens=tokens+?, usd=usd+? WHERE id=?", (cuenta["consultas"], cuenta["tokens"], cuenta["usd"], ACTUAL["id"]))


def limite(cuenta=None, ahora=None):
    """Motivo para dejar de trabajar, o vacío. Se mira antes de cada consulta."""
    if not abierto():
        return "El turno de noche terminó."
    ahora, l, g = ahora or dt.datetime.now(), limites(), _gasto(cuenta)
    if ahora.timestamp() - ACTUAL["inicio"] >= l["max_minutos"] * 60:
        return f"Se cumplió el límite de {l['max_minutos']} minutos."
    if g["consultas"] >= l["max_consultas"]:
        return f"Se alcanzó el límite de {l['max_consultas']} consultas."
    if l["max_usd"] and g["usd"] >= l["max_usd"]:
        return f"Se alcanzó el presupuesto de {l['max_usd']} dólares."
    if not ACTUAL["manual"] and not _ventana(ahora):
        return f"Son más de las {l['hasta']}."
    return ""


def _despierto(si):
    if WIN:  # solo mientras trabaja: evita que el PC se duerma a mitad
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if si else 0x80000000)


def pendientes():
    with memoria.db() as c:
        ts = [agentes._fila(f) for f in c.execute("SELECT * FROM tareas WHERE noche=1 AND estado IN ('en espera','en curso','en revisión') ORDER BY prioridad DESC, id")]
        os_ = [dict(f) for f in c.execute("SELECT * FROM objetivos WHERE noche=1 AND estado='planificando'")]
    return ts, os_


def empezar(manual=False):
    if abierto():
        raise ValueError("El turno de noche ya está en marcha.")
    ts, os_ = pendientes()
    if manual and not ts and not os_ and not limites()["revisar"]:
        raise ValueError("No hay trabajo nocturno. Crea una tarea u objetivo y márcalo para la noche.")
    with memoria.db() as c:
        id = c.execute("INSERT INTO turnos(inicio,limites) VALUES(?,?)", (time.time(), json.dumps(limites(), ensure_ascii=False))).lastrowid
    ACTUAL.update(id=id, inicio=time.time(), manual=manual)
    bus.publicar("agentes", "turno", {"turno": id, "a": "en marcha", "detalle": f"Empieza el turno de noche con {len(ts)} tareas y {len(os_)} objetivos por planificar."}, "baja", f"turno:{id}")
    agentes._despertar.set()
    return id


def terminar(motivo):
    id = ACTUAL["id"]
    if id is None:
        return
    pruebas = ""
    if limites()["revisar"] and motivo == "Trabajo completado.":
        from . import mejora
        pruebas = mejora.revision()
    with memoria.db() as c:
        c.execute("UPDATE turnos SET fin=?, motivo=?, pruebas=? WHERE id=?", (time.time(), motivo, pruebas, id))
    ACTUAL.update(id=None, inicio=0, manual=False)
    _despierto(False)
    f = informe(id)
    with memoria.db() as c:
        c.execute("UPDATE turnos SET informe=? WHERE id=?", (f, id))
    bus.publicar("agentes", "turno", {"turno": id, "a": "terminado", "detalle": motivo}, "normal", f"turno:{id}")
    avisos.avisar("Turno de noche terminado", f"{motivo} Informe en Documentos/ULTRON/{f}", "normal", "agentes")


def detener():
    if not abierto():
        raise ValueError("El turno de noche no está en marcha.")
    t = agentes.tarea(agentes.ACTUAL["id"]) if agentes.ACTUAL["id"] else None
    if t and t["noche"]:
        agentes.cancelar(t["id"], "en espera")
    terminar("Lo detuviste.")


def reloj(ahora=None):
    """Lo llama el trabajador entre tareas."""
    ahora = ahora or dt.datetime.now()
    if abierto():
        if m := limite(ahora=ahora):
            return terminar(m)
        _despierto(True)
        ts, os_ = pendientes()
        if not os_ and not any(t["estado"] != "en espera" or not t["depende"] or agentes.siguiente() for t in ts):
            terminar("Trabajo completado.")
        return
    v = _ventana(ahora) if limites()["activo"] else None
    if v and not agentes.quieto():
        ult = listar(1)
        if not ult or ult[0]["inicio"] < v.timestamp():  # un turno por noche
            ts, os_ = pendientes()
            if ts or os_ or limites()["revisar"]:
                empezar()


def informe(id):
    t = turno(id)
    with memoria.db() as c:
        ts = [agentes._fila(f) for f in c.execute("SELECT * FROM tareas WHERE turno=? ORDER BY id", (id,))]
    h = lambda x: f"{dt.datetime.fromtimestamp(x):%d/%m/%Y %H:%M}"
    l = [f"# Turno de noche {id}", "", f"De {h(t['inicio'])} a {h(t['fin'])}. Terminó porque: {t['motivo']}",
         f"Consultas: {t['consultas']}. Tokens: {t['tokens']}. Coste estimado: {t['usd']:.3f} dólares.", f"Tareas trabajadas: {len(ts)}. Completadas: {sum(x['estado'] == 'terminada' for x in ts)}.", ""]
    for x in ts:
        l += [f"## {x['titulo']}", f"- Estado: {x['estado']}. Intentos: {x['intentos']}. Tiempo: {x['segundos'] / 60:.1f} min. IA: {x['proveedor'] or 'ninguna'}."]
        l += [f"- Archivo {objetivos.huella(a)}" for a in agentes.archivos(x)] + ([f"- Error: {x['error']}"] if x["error"] else []) + ["", (x["resultado"] or "Sin resultado.").strip()[:3000], ""]
    if t["pruebas"]:
        l += ["## Revisión de ULTRON", t["pruebas"], ""]
    f = carpeta_trabajo() / "informes" / f"turno_{id}.md"
    f.parent.mkdir(exist_ok=True)
    f.write_text("\n".join(l), encoding="utf-8")
    return f"informes/turno_{id}.md"


def vista():
    ts, os_ = pendientes()
    a = turno(ACTUAL["id"]) if abierto() else None
    return {"limites": limites(), "actual": a and {**a, "gasto": _gasto(agentes.ACTUAL.get("cuenta"))}, "turnos": listar(), "pendientes": [agentes.ficha(t) for t in ts], "por_planificar": os_}
