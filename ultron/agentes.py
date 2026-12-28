"""Agentes y su gestor de tareas: un solo trabajador, dependencias, reintentos y recuperación tras un cierre.

Estados: bandeja -> en espera -> en curso -> en revisión -> terminada | por revisar | falló.
Aparte: pausada, bloqueada (falló algo de lo que depende) y cancelada. Los objetivos (objetivos.py) solo crean y agrupan estas mismas tareas.
"""
import hashlib, json, re, threading, time
from . import avisos, bus, dev, local, memoria, proveedores as prov
from .base import LOCK, config, load, save

LEER = ["recall", "contexto", "resumen_sesion"]
AGENTES = {
    "investigador": {"nombre": "Investigador", "objetivo": "Busca y contrasta información pública.",
                     "instrucciones": "Usa Wikipedia y lee páginas. Cita la dirección de cada fuente. Separa lo leído de lo que deduces.",
                     "herramientas": ["wikipedia", "leer_web", "recall", "leer_archivo", "escribir_archivo"]},
    "operador": {"nombre": "Operador", "objetivo": "Revisa el estado del PC y abre lo que haga falta.",
                 "instrucciones": "Mide antes de opinar. Propón cambios; no cierres programas.",
                 "herramientas": ["system_status", "procesos", "open_app", "find_files", "diagnostico", "escribir_archivo", *LEER]},
    "gestor": {"nombre": "Gestor de proyectos", "objetivo": "Ordena notas, recuerdos, pendientes y archivos de trabajo.",
               "instrucciones": "Parte de lo guardado. No inventes pendientes.",
               "herramientas": ["list_notes", "add_note", "remember", "add_reminder", "listar_archivos", "leer_archivo", "escribir_archivo", *LEER]},
    "redactor": {"nombre": "Desarrollador", "objetivo": "Escribe código y documentos en la carpeta de trabajo.",
                 "instrucciones": "Lee antes de modificar. Escribe archivos completos. No puedes ejecutar código: dilo si hace falta probarlo.",
                 "herramientas": ["listar_archivos", "leer_archivo", "escribir_archivo", "recall"]},
    "gaming": {"nombre": "Gaming", "objetivo": "Analiza la selección y tus datos de League.",
               "instrucciones": "Usa solo lo que informe League Bridge. No ejecutas acciones en el juego: recomiendas y el usuario decide.",
               "herramientas": ["lol_ver_estado", *LEER]},
    "analista": {"nombre": "Analista de ULTRON", "objetivo": "Revisa el código y los fallos de ULTRON y explica qué mejorar.",
                 "instrucciones": "Usa el análisis automático y cita archivo y línea. No modificas nada: las mejoras las autoriza el usuario en Mejoras.",
                 "herramientas": ["analizar_ultron", "diagnostico", "resumen_sesion", "escribir_archivo"]},
}
FIJOS = tuple(AGENTES)
COLUMNAS = {"titulo": "TEXT DEFAULT ''", "prioridad": "INTEGER DEFAULT 1", "limite": "REAL", "etiquetas": "TEXT DEFAULT '[]'", "objetivo": "INTEGER",
            "depende": "TEXT DEFAULT '[]'", "intentos": "INTEGER DEFAULT 0", "cortes": "INTEGER DEFAULT 0", "esperas": "INTEGER DEFAULT 0", "proximo": "REAL DEFAULT 0",
            "error": "TEXT DEFAULT ''", "actualizada": "REAL", "hechas": "TEXT DEFAULT '[]'", "noche": "INTEGER DEFAULT 0", "privada": "INTEGER DEFAULT 0",
            "consultas": "INTEGER DEFAULT 0", "tokens": "INTEGER DEFAULT 0", "usd": "REAL DEFAULT 0", "segundos": "REAL DEFAULT 0", "turno": "INTEGER", "proyecto": "INTEGER", "permiso": "TEXT DEFAULT ''", "previos": "TEXT DEFAULT ''"}
ABIERTAS = ("bandeja", "en espera", "pausada", "en curso", "en revisión", "por revisar", "por autorizar", "bloqueada")
ROTAS = ("falló", "cancelada", "bloqueada", "interrumpida")
MAX_INTENTOS, MAX_CORTES, MAX_ABIERTAS = 3, 5, 200
PASOS, SEGUNDOS, PASOS_DEV, SEGUNDOS_DEV = 14, 1500, 60, 5400          # un agente trabaja sin nadie esperando: tiene más margen que la conversación
ACTUAL = {"id": None, "turno": None, "fase": "", "motivo": "", "proveedor": "", "desde": 0, "cuenta": None}
_despertar = threading.Event()


# ---------- agentes ----------
def cargar():
    """Agentes creados por el usuario. No pueden recibir herramientas reservadas a sus órdenes directas."""
    from . import cerebro
    for k in [k for k in AGENTES if k not in FIJOS]:
        del AGENTES[k]
    for k, a in load("agentes.json", {}).items():
        AGENTES[k] = {**a, "propio": True}
    cerebro.CATALOGO["delegar"]["esquema"]["input_schema"]["properties"]["agente"]["enum"] = list(AGENTES)


def permitidas():
    from . import cerebro
    return {n: h for n, h in cerebro.catalogo().items() if not h["solo_usuario"]}


def guardar_agente(d):
    nombre, objetivo = str(d.get("nombre", "")).strip()[:40], str(d.get("objetivo", "")).strip()[:200]
    if not nombre or not objetivo:
        raise ValueError("Falta el nombre o la especialidad.")
    hs = [h for h in d.get("herramientas") or [] if isinstance(h, str)]
    if malas := set(hs) - set(permitidas()):
        raise ValueError(f"Un agente no puede usar: {', '.join(sorted(malas))}.")
    with LOCK:
        mios = load("agentes.json", {})
        id = d.get("id") or "a_" + (re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_") or "agente")
        if id in FIJOS or (d.get("id") and id not in mios):
            raise ValueError("Ese agente viene con ULTRON y no se edita aquí.")
        if not d.get("id") and id in mios:
            raise ValueError("Ya hay un agente con ese nombre.")
        mios[id] = {"nombre": nombre, "objetivo": objetivo, "instrucciones": str(d.get("instrucciones", ""))[:2000], "herramientas": hs}
        save("agentes.json", mios)
    cargar()
    bus.publicar("agentes", "agente", {"agente": id, "detalle": f"Agente guardado: {nombre}"}, "baja")
    return id


def borrar_agente(id):
    with memoria.db() as c:
        if c.execute(f"SELECT 1 FROM tareas WHERE agente=? AND estado IN ({','.join('?' * len(ABIERTAS))})", (id, *ABIERTAS)).fetchone():
            raise ValueError("Ese agente tiene tareas abiertas. Termínalas o reasígnalas antes.")
    with LOCK:
        mios = load("agentes.json", {})
        if id not in mios:
            raise ValueError("Ese agente viene con ULTRON y no se puede borrar.")
        del mios[id]
        save("agentes.json", mios)
    cargar()


# ---------- datos ----------
def preparar():
    with memoria.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS tareas(id INTEGER PRIMARY KEY, creada REAL, fin REAL, agente TEXT, encargo TEXT,
                     estado TEXT, resultado TEXT, evaluacion TEXT, pasos TEXT, proveedor TEXT)""")
    memoria.columnas("tareas", COLUMNAS)


def recuperar():
    """Lo que estaba a medias al cerrarse ULTRON vuelve a la cola con lo que ya había hecho."""
    with memoria.db() as c:
        filas = [dict(f) for f in c.execute("SELECT * FROM tareas WHERE estado IN ('en curso','en revisión')")]
    for t in filas:
        if t["cortes"] + 1 > MAX_CORTES:
            cambiar(t["id"], "falló", "ULTRON se cerró varias veces durante esta tarea.", error="Se interrumpió demasiadas veces.", fin=time.time())
        else:
            cambiar(t["id"], "en espera", "Se reanuda tras el cierre de ULTRON.", cortes=t["cortes"] + 1)


def iniciar():
    preparar()
    cargar()
    recuperar()
    threading.Thread(target=bucle, daemon=True).start()


def _fila(f):
    d = dict(f)
    for k in ("etiquetas", "depende", "hechas"):
        d[k] = json.loads(d.get(k) or "[]")
    return d


def tarea(id):
    with memoria.db() as c:
        f = c.execute("SELECT * FROM tareas WHERE id=?", (id,)).fetchone()
    return _fila(f) if f else None


def _exigir(id):
    t = tarea(int(id))
    if not t:
        raise ValueError("Esa tarea no existe.")
    return t


def listar(n=30):
    with memoria.db() as c:
        return [{**_fila(f), "pasos": json.loads(f["pasos"] or "[]")} for f in c.execute("SELECT * FROM tareas ORDER BY id DESC LIMIT ?", (n,))]


def _poner(id, **c):
    c["actualizada"] = time.time()
    c = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in c.items()}
    with memoria.db() as d:
        d.execute(f"UPDATE tareas SET {','.join(k + '=?' for k in c)} WHERE id=?", (*c.values(), id))
    bus.tocar()


def anotar(id, tipo, detalle, prioridad="baja", **mas):
    """Una línea en el historial de la tarea, que es también la actividad en vivo."""
    t = tarea(id) or {}
    try:
        bus.publicar("agentes", tipo, {"tarea": id, "titulo": t.get("titulo") or (t.get("encargo") or "")[:80], "agente": t.get("agente") or "", "detalle": str(detalle)[:400], **mas}, prioridad, f"tarea:{id}")
    except bus.Rechazado:
        pass  # demasiados avisos por minuto: el estado ya quedó guardado


def cambiar(id, estado, detalle="", **campos):
    antes = (tarea(id) or {}).get("estado")
    _poner(id, estado=estado, **campos)
    anotar(id, "tarea", detalle, de=antes, a=estado)
    _despertar.set()


# ---------- órdenes del usuario ----------
def _campos(d):
    c = {}
    if "titulo" in d:
        c["titulo"] = str(d["titulo"]).strip()[:120]
    if "encargo" in d:
        c["encargo"] = str(d["encargo"]).strip()[:4000]
    if "agente" in d:
        c["agente"] = str(d["agente"] or "")
        if c["agente"] and c["agente"] not in AGENTES:
            raise ValueError("Ese agente no existe.")
    if "prioridad" in d:
        c["prioridad"] = max(0, min(3, int(d["prioridad"])))
    if "limite" in d:
        c["limite"] = float(d["limite"]) if d["limite"] else None
    if "etiquetas" in d:
        c["etiquetas"] = [str(e).strip()[:24] for e in d["etiquetas"] if str(e).strip()][:6]
    for k in ("noche", "privada"):
        if k in d:
            c[k] = int(bool(d[k]))
    return c


def crear(d):
    """Sin agente queda en la bandeja; con agente, en espera de su turno."""
    c = _campos({"titulo": "", "agente": "", "encargo": "", **d})
    if not c["encargo"]:
        c["encargo"] = c["titulo"]
    if not c["encargo"]:
        raise ValueError("Falta el encargo.")
    if not c["titulo"]:
        c["titulo"] = c["encargo"].splitlines()[0][:80]
    c["depende"] = [int(x) for x in d.get("depende") or []]
    for x in c["depende"]:
        _exigir(x)  # solo tareas que ya existen: no puede haber ciclos
    c.update({k: d[k] for k in ("objetivo", "turno", "proyecto") if d.get(k)})
    if c.get("proyecto"):
        dev.proyecto(int(c["proyecto"]))
    with memoria.db() as b:
        if b.execute(f"SELECT COUNT(*) FROM tareas WHERE estado IN ({','.join('?' * len(ABIERTAS))})", ABIERTAS).fetchone()[0] >= MAX_ABIERTAS:
            raise ValueError(f"Ya hay {MAX_ABIERTAS} tareas abiertas.")
        id = b.execute("INSERT INTO tareas(creada,estado) VALUES(?,'bandeja')", (time.time(),)).lastrowid
    _poner(id, **c)
    cambiar(id, "en espera" if c["agente"] else "bandeja", "Tarea creada.")
    return id


def encargar(agente, encargo):
    if agente not in AGENTES:
        raise ValueError("Ese agente no existe.")
    if not encargo.strip():
        raise ValueError("Falta el encargo.")
    return crear({"agente": agente, "encargo": encargo})


def editar(id, d):
    t = _exigir(id)
    if t["estado"] in ("en curso", "en revisión"):
        raise ValueError("Está trabajando en ella. Páusala para editarla.")
    c = _campos(d)
    if "encargo" in c and not c["encargo"]:
        raise ValueError("El encargo no puede quedar vacío.")
    _poner(t["id"], **c)
    anotar(t["id"], "tarea_editada", "Cambiaste " + ", ".join(k for k in c) + ".")
    if "agente" in c:
        if c["agente"] and t["estado"] == "bandeja":
            cambiar(t["id"], "en espera", f"Asignada a {AGENTES[c['agente']]['nombre']}.")
        elif not c["agente"] and t["estado"] in ("en espera", "pausada", "bloqueada"):
            cambiar(t["id"], "bandeja", "Sin asignar.")


def cancelar(id, motivo="cancelada"):
    """Corta el trabajo en curso. motivo: cancelada, pausada o en espera (vuelve a la cola)."""
    t = _exigir(id)
    if ACTUAL["id"] == t["id"] and ACTUAL["turno"]:
        ACTUAL["motivo"] = motivo
        ACTUAL["turno"].set()
        if local.E["de"] == "agente":
            local.interrumpir()
    elif t["estado"] in ABIERTAS:
        cambiar(t["id"], motivo, "La cancelaste." if motivo == "cancelada" else "La pausaste.", **({"fin": time.time()} if motivo == "cancelada" else {}))


def accion(id, que, texto=""):
    """Todo lo que el usuario puede hacer con una tarea desde el tablero."""
    t = _exigir(id)
    e = t["estado"]

    def exigir(*estados):
        if e not in estados:
            raise ValueError(f"No se puede: la tarea está {e}.")
    if que == "cancelar":
        exigir(*ABIERTAS)
        cancelar(id)
    elif que == "pausar":
        exigir("en espera", "en curso", "en revisión")
        cancelar(id, "pausada")
    elif que == "bandeja":
        exigir("en espera", "pausada", "bloqueada")
        _poner(id, agente="")
        cambiar(id, "bandeja", "Sin asignar.")
    elif que in ("reanudar", "reintentar"):
        exigir("pausada", "en espera", "falló", "bloqueada", "interrumpida", "cancelada", "por revisar", "terminada")
        if not t["agente"]:
            raise ValueError("Primero asígnale un agente.")
        limpio = {} if que == "reanudar" else {"intentos": 0, "cortes": 0, "esperas": 0, "fin": None, "error": "", "evaluacion": ""}
        if texto.strip():
            memoria.guardar_mensaje("user", texto, f"tarea:{id}")
        cambiar(id, "en espera", "La reanudaste." if que == "reanudar" else "Pediste repetirla.", proximo=0, **limpio)
    elif que == "primera":
        exigir("en espera", "pausada")
        if not t["agente"]:
            raise ValueError("Primero asígnale un agente.")
        cambiar(id, "en espera", "Pasa a ser la primera.", prioridad=3, proximo=0)
    elif que == "aceptar":
        exigir("por revisar")
        cambiar(id, "terminada", "Aceptaste el resultado.", fin=time.time())
    elif que in ("autorizar", "denegar"):
        exigir("por autorizar")
        p = json.loads(t["permiso"])
        if que == "autorizar":
            _poner(id, permiso=json.dumps({**p, "si": True}, ensure_ascii=False))
        else:
            _poner(id, permiso="", hechas=[*t["hechas"], [p["herramienta"], p["args"], False, "El usuario NO lo autorizó. No insistas: busca otra forma o explica qué falta."]])
        cambiar(id, "en espera", "Lo autorizaste: " + p["pregunta"] if que == "autorizar" else "No lo autorizaste.", proximo=0)
    elif que == "comentar":
        if not texto.strip():
            raise ValueError("Escribe el comentario.")
        memoria.guardar_mensaje("user", texto, f"tarea:{id}")
        anotar(id, "comentario", texto)
    else:
        raise ValueError("Acción desconocida.")
    from . import objetivos
    objetivos.actualizar(t["objetivo"])


# ---------- planificador ----------
def siguiente(ahora=None):
    """La próxima tarea que puede empezar: por prioridad, fecha límite y antigüedad."""
    from . import noche
    ahora = ahora or time.time()
    with memoria.db() as c:
        estados = {f["id"]: f["estado"] for f in c.execute("SELECT id, estado FROM tareas")}
        filas = [_fila(f) for f in c.execute("SELECT * FROM tareas WHERE estado IN ('en espera','bloqueada') ORDER BY prioridad DESC, limite IS NULL, limite, id")]
        parados = {f["id"] for f in c.execute("SELECT id FROM objetivos WHERE estado IN ('pausado','cancelado','planificando')")}
    listas = []
    for t in filas:
        rotas = [d for d in t["depende"] if estados.get(d, "cancelada") in ROTAS]
        if rotas and t["estado"] == "en espera":
            estados[t["id"]] = "bloqueada"
            cambiar(t["id"], "bloqueada", f"Depende de la tarea {rotas[0]}, que no se completó.")
        elif not rotas and t["estado"] == "bloqueada" and t["depende"]:
            cambiar(t["id"], "en espera", "Ya puede continuar.")
            t["estado"] = "en espera"
        if t["estado"] == "en espera" and not rotas and t["agente"] in AGENTES and t["objetivo"] not in parados and (t["proximo"] or 0) <= ahora \
                and all(estados.get(d) == "terminada" for d in t["depende"]) and (not t["noche"] or noche.abierto()):
            listas.append(t)
    return listas[0] if listas else None


def archivos(t):
    return sorted({h[1]["nombre"] for h in t["hechas"] if h[0] == "escribir_archivo" and h[2] and isinstance(h[1], dict) and "nombre" in h[1]})


def _previo(t):
    """Resultados de las tareas de las que depende: (texto para el modelo, direcciones que puede abrir, si hay contenido de internet, si lo hay de un proyecto)."""
    from . import cerebro
    texto, vistas, ajeno = "", "", False
    for d in t["depende"]:
        x = tarea(d)
        texto += f"\n<resultado_previo tarea=\"{x['titulo']}\" archivos=\"{', '.join(archivos(x))}\">\n{(x['resultado'] or '')[:3500]}\n</resultado_previo>"
        vistas += "\n".join(h[3] for h in x["hechas"])
    # el origen se hereda por toda la cadena: lo leído en la primera tarea sigue siendo ajeno en la última
    cola, vistos, usadas = list(t["depende"]), set(), set()
    while cola:
        d = cola.pop()
        if d not in vistos and (x := tarea(d)):
            vistos.add(d)
            cola += x["depende"]
            usadas |= {h[0] for h in x["hechas"]}
    return texto, vistas, bool(usadas & cerebro.AJENO), bool(usadas & cerebro.PROYECTO)


def _permiso(t):
    """Lo que se va a autorizar, entero: la pregunta resume, el detalle no esconde nada."""
    p = json.loads(t["permiso"])
    return {"pregunta": p["pregunta"], "detalle": "\n".join(f"{k}: {dev.a_la_vista(v)}" for k, v in p["args"].items())}


def ficha(t):
    """Lo que enseña una tarjeta del tablero."""
    return {**{k: t[k] for k in ("id", "titulo", "agente", "estado", "prioridad", "limite", "etiquetas", "objetivo", "depende", "intentos", "cortes", "error", "noche", "privada", "creada", "actualizada", "fin", "proveedor", "proyecto", "consultas", "tokens", "usd", "segundos")},
            "titulo": t["titulo"] or (t["encargo"] or "")[:80], "encargo": (t["encargo"] or "")[:220], "acciones": len(t["hechas"]), "fase": ACTUAL["fase"] if t["id"] == ACTUAL["id"] else "", "permiso": _permiso(t) if t["estado"] == "por autorizar" and t["permiso"] else None,
            "proximo": t["proximo"] if t["estado"] == "en espera" and (t["proximo"] or 0) > time.time() else None}


ESPERAN = set()


def estado_agente(id, ultimas, espera, hay_ia):
    """Solo lo que está pasando de verdad."""
    if ACTUAL["id"] and (tarea(ACTUAL["id"]) or {}).get("agente") == id:
        return {"pensando": "Pensando", "ejecutando": "Ejecutando", "en revisión": "En revisión"}.get(ACTUAL["fase"], "Pensando")
    if espera == id or id in ESPERAN:
        return "Esperando autorización"
    if not hay_ia:
        return "Desconectado"
    u = ultimas.get(id)
    if u and u["fin"] and time.time() - u["fin"] < 300:
        return {"terminada": "Completado", "falló": "Error"}.get(u["estado"], "Disponible")
    return "Disponible"


def vista():
    """Todo lo que necesita el Centro de Mando en una sola lectura."""
    from . import cerebro, noche, objetivos
    with memoria.db() as c:
        abiertas = [_fila(f) for f in c.execute(f"SELECT * FROM tareas WHERE estado NOT IN ('terminada','cancelada') ORDER BY prioridad DESC, limite IS NULL, limite, id")]
        cerradas = [_fila(f) for f in c.execute("SELECT * FROM tareas WHERE estado IN ('terminada','cancelada') ORDER BY fin DESC LIMIT 40")]
        cuenta = {f["estado"]: f["n"] for f in c.execute("SELECT estado, COUNT(*) n FROM tareas GROUP BY estado")}
        hoy = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        hoy = c.execute("SELECT COUNT(*) FROM tareas WHERE estado='terminada' AND fin>=?", (hoy,)).fetchone()[0]
        ultimas = {}
        for f in c.execute("SELECT agente, estado, fin, actualizada, proveedor FROM tareas ORDER BY actualizada"):
            ultimas[f["agente"]] = dict(f)
    ESPERAN.clear()
    ESPERAN.update(t["agente"] for t in abiertas if t["estado"] == "por autorizar")
    lista = prov.candidatos(4000, herramientas=True)
    with LOCK:
        origen = next((p[3] for p in cerebro.PENDIENTES.values() if p[2] > time.time()), "")
    espera = next((k for k, a in AGENTES.items() if origen.startswith(f"Agente {a['nombre']} (")), "")
    act = tarea(ACTUAL["id"]) if ACTUAL["id"] else None
    ags = []
    for k, a in AGENTES.items():
        mia = act if act and act["agente"] == k else None
        ags.append({"id": k, "nombre": a["nombre"], "objetivo": a["objetivo"], "propio": bool(a.get("propio")), "herramientas": a["herramientas"], "instrucciones": a["instrucciones"],
                    "estado": estado_agente(k, ultimas, espera, bool(lista) or bool(mia)), "tarea": mia and {"id": mia["id"], "titulo": mia["titulo"]},
                    "modelo": prov.INFO.get(ACTUAL["proveedor"] or (lista[0] if lista else ""), {}).get("nombre", "") if mia or lista else "", "ultima": (ultimas.get(k) or {}).get("actualizada"),
                    "abiertas": sum(t["agente"] == k for t in abiertas)})
    return {"agentes": ags, "tareas": [ficha(t) for t in abiertas + cerradas], "cuenta": cuenta, "hoy": hoy, "objetivos": objetivos.listar(20), "parado": config()["parada"], "juego": config()["perfil"] == "gaming",
            "noche": noche.abierto(), "modelo": prov.INFO[lista[0]]["nombre"] if lista else "", "proveedores": [{"nombre": p["nombre"], "ok": p["ok"], "motivo": p["motivo"], "herramientas": p["herramientas"]} for p in prov.estado() if p["en_uso"]]}


def detalle(id):
    from . import cerebro, objetivos
    t = _exigir(id)
    cat = cerebro.catalogo()
    return {**ficha(t), "encargo": t["encargo"], "resultado": t["resultado"], "evaluacion": t["evaluacion"], "esperas": t["esperas"], "tarde": bool(t["limite"] and t["limite"] < time.time() and t["estado"] in ABIERTAS),
            "archivos": [objetivos.huella(a) for a in archivos(t)],
            "acciones": [{"nombre": h[0], "texto": cat.get(h[0], {}).get("esquema", {}).get("description", h[0]), "ok": h[2], "resultado": str(h[3])[:400], "cambia": not cat.get(h[0], {}).get("lectura")} for h in t["hechas"]],
            "historial": bus.de(f"tarea:{t['id']}"), "conversacion": memoria.historial(60, f"tarea:{t['id']}"),
            "plan": objetivos.objetivo(t["objetivo"]), "hermanas": [ficha(x) for x in objetivos.tareas(t["objetivo"])] if t["objetivo"] else [],
            "dependencias": [ficha(x) for x in (tarea(d) for d in t["depende"]) if x]}


HERRAMIENTAS_DEV = {"redactor": None, "analista": True, "investigador": True}   # None: todas; True: solo las de lectura


def _con_proyecto(t, a):
    """En una tarea de un proyecto, el agente suma las herramientas de desarrollo que le tocan."""
    from .herramientas import DEV
    if not t.get("proyecto") or t["agente"] not in HERRAMIENTAS_DEV:
        return a["herramientas"]
    # sin leer_web: con contenido de internet delante no se programa; eso lo hace el investigador en otra tarea
    return [x["esquema"]["name"] for x in DEV if x["lectura"] or HERRAMIENTAS_DEV[t["agente"]] is None] + [h for h in a["herramientas"] if t["agente"] != "redactor"]


def _autorizada(t, a):
    """Hace lo que el usuario autorizó, tal cual lo leyó, antes de seguir."""
    from . import cerebro
    p = json.loads(t["permiso"] or "{}")
    if not p.get("si"):
        return
    _poner(t["id"], permiso="", hechas=[*t["hechas"], [p["herramienta"], p["args"], None, "Interrumpida: no se sabe si terminó."]])
    r = cerebro.ejecutar(p["herramienta"], p["args"], f"Agente {a['nombre']} (autorizada por el usuario)", confirmado=True, autonoma=True)
    t["hechas"].append([p["herramienta"], p["args"], r["ok"], r["texto"][:4000]])
    _poner(t["id"], hechas=t["hechas"])


def _huellas():
    return {x["ruta"]: hashlib.sha256((x["estado"] + x["diff"]).encode()).hexdigest()[:16] for x in dev.cambios()}


def _evidencia(t):
    """Para quien revisa: los cambios y las pruebas de verdad, no el relato del agente."""
    if not t.get("proyecto"):
        return ""
    ya = json.loads(tarea(t["id"])["previos"] or "{}")  # cambios que estaban sin aceptar antes de esta tarea: no son suyos
    huellas = _huellas()
    cs, de_antes = [x for x in dev.cambios() if ya.get(x["ruta"]) != huellas[x["ruta"]]], [r for r in ya if huellas.get(r) == ya[r]]
    with memoria.db() as c:
        p = c.execute("SELECT comando, codigo, datos FROM dev_comandos WHERE tarea=? AND tipo IN ('pruebas','compilacion') ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone()
    raiz, idos = dev.raiz(), [r for r in ya if r not in huellas]
    quitados, repuestos = [r for r in idos if not (raiz / r).exists()], [r for r in idos if (raiz / r).exists()]
    return "Cambios hechos durante esta tarea: " + (", ".join([f"{x['estado']} {x['ruta']}" for x in cs] + [f"borrado {r} (ya no existe en el proyecto)" for r in quitados]) or "ninguno") + ".\n" \
        + (f"Ya estaban cambiados antes y esta tarea no los tocó: {', '.join(de_antes)[:600]}.\n" if de_antes else "") \
        + (f"Quedaron como antes de los cambios sin aceptar: {', '.join(repuestos)[:600]}.\n" if repuestos else "") + "\n".join(x["diff"] for x in cs)[:7000] \
        + (f"\nÚltima prueba: {p['comando']}, código {p['codigo']}, {p['datos']}" if p else "\nNo se ejecutaron pruebas en esta tarea.")


def _fase(nombre, proveedor=""):
    ACTUAL.update(fase=nombre, **({"proveedor": proveedor} if proveedor else {}))
    bus.tocar()


def trabajar(id):
    from . import cerebro, noche, objetivos
    t = tarea(id)
    if not t or t["estado"] != "en espera" or t["agente"] not in AGENTES:
        return
    a = AGENTES[t["agente"]]
    turno = noche.ACTUAL["id"] if t["noche"] else None
    ACTUAL.update(id=id, turno=threading.Event(), motivo="", desde=time.time(), proveedor="")
    _fase("pensando")
    cambiar(id, "en curso", f"{a['nombre']} empieza a trabajar." if not t["intentos"] else f"{a['nombre']} lo intenta de nuevo ({t['intentos'] + 1}).", turno=turno)
    cuenta = {"consultas": 0, "tokens": 0, "usd": 0.0}
    prov.HILO.cuenta = ACTUAL["cuenta"] = cuenta
    maximo = noche.limites()["max_intentos"] if turno else MAX_INTENTOS
    previo, vistas, ajeno, de_proyecto = _previo(t)
    dev.HILO.proyecto, dev.HILO.tarea, dev.HILO.cancelar = t.get("proyecto"), id, ACTUAL["turno"]
    if t.get("proyecto") and not t["previos"]:
        try:
            _poner(id, previos=_huellas())
        except (OSError, ValueError):
            pass  # el fallo del proyecto lo cuenta la propia tarea al intentar usarlo
    ultimo = [time.time()]

    def nuevos():
        """Lo que el usuario escribió mientras el agente trabajaba."""
        ms = [m for m in memoria.historial(8, f"tarea:{id}") if m["rol"] == "user" and m["ts"] > ultimo[0]]
        if ms:
            ultimo[0] = ms[-1]["ts"]
        return "\n".join(m["texto"] for m in ms)
    notas = "\n".join(f"- {m['texto']}" for m in memoria.historial(8, f"tarea:{id}") if m["rol"] == "user")

    def guardar(hechas):
        _poner(id, hechas=[list(h) for h in hechas])
    fin, avisar = {}, True
    try:
        _autorizada(t, a)
        suyas = _con_proyecto(t, a)
        r = cerebro.razonar(t["encargo"] + (f"\n\n<comentarios_del_usuario>\n{notas}\n</comentarios_del_usuario>" if notas else "")
                            + (f"\n\nUn intento anterior no fue válido: {t['error']}\nCorrígelo." if t["intentos"] and t["error"] else ""),
                            cancelar=ACTUAL["turno"], permitidas=noche.filtrar(suyas) if turno else suyas, origen="Agente " + a["nombre"],
                            extra=f"Ahora trabajas como agente {a['nombre']}. Objetivo: {a['objetivo']} {a['instrucciones']} "
                                  "Entrega un resultado final completo; el usuario no puede responderte." + (f"\nProyecto: {dev.proyecto()['nombre']}. " + dev.INSTRUCCIONES if t.get("proyecto") else ""), autonoma=True, nuevos=nuevos,
                            previas=[tuple(h) for h in t["hechas"]], datos=previo, leido=vistas, ajeno=ajeno, de_proyecto=de_proyecto, al_paso=_fase, al_actuar=guardar,
                            parar=(lambda: noche.limite(cuenta)) if turno else None, pasos_max=PASOS_DEV if t.get("proyecto") else PASOS, segundos=SEGUNDOS_DEV if t.get("proyecto") else SEGUNDOS,
                            privado=bool(t["privada"]), sin_pago=bool(turno) and not noche.limites()["max_usd"])
        base = {"resultado": r["text"], "pasos": r["acciones"], "proveedor": r["via"]}
        if ACTUAL["turno"].is_set():
            m = ACTUAL["motivo"] or "en espera"  # sin motivo: fue la parada de emergencia, y la tarea no se pierde
            cambiar(id, m, {"cancelada": "La cancelaste.", "pausada": "La pausaste."}.get(m, "Detenida por la parada de emergencia."), **({"fin": time.time()} if m == "cancelada" else {}))
            avisar = False
        elif r.get("autorizar"):
            _poner(id, permiso=json.dumps(r["autorizar"], ensure_ascii=False))
            cambiar(id, "por autorizar", r["autorizar"]["pregunta"])
            avisos.avisar(f"{a['nombre']} necesita tu permiso", r["autorizar"]["pregunta"][:200], "alta", "agentes")
            avisar = False
        elif r.get("limite"):
            cambiar(id, "en espera", r["limite"])
            avisar = False
        elif r.get("sin_modelo") and not r.get("fallo_modelo"):
            # no es culpa de la tarea: espera a que haya una IA, sin gastar intentos
            n = t["esperas"] + 1
            cambiar(id, "en espera", "Espera a que haya una IA disponible." if n == 1 else f"Sigue sin haber una IA disponible ({n}).", esperas=n,
                    proximo=time.time() + min(600, 60 * n), error=r["text"][:300])
            avisar = False
        else:
            if r.get("incompleta") or r.get("sin_modelo"):
                fallo, ev, humano = r["text"], "", False
            else:
                _poner(id, **base)
                cambiar(id, "en revisión", "Otra consulta revisa el resultado.")
                _fase("en revisión")
                ev = cerebro.revisar(t["encargo"], r["text"], r["acciones"], archivos(tarea(id)), privado=bool(t["privada"]), evidencia=_evidencia(t))
                fallo, humano = (ev, True) if re.match(r"\W*no cumple", ev, re.I) else ("", False)
                malas = sum(not x["ok"] for x in r["acciones"])
                if malas:
                    ev += f" {malas} de {len(r['acciones'])} acciones fallaron."
            fin = {**base, "evaluacion": ev, "error": fallo[:600], "intentos": t["intentos"] + 1}
    except Exception as e:
        fin, humano = {"error": str(e) or type(e).__name__, "intentos": t["intentos"] + 1, "resultado": str(e)}, False
    finally:
        dev.HILO.proyecto = dev.HILO.tarea = dev.HILO.cancelar = None
        prov.HILO.cuenta = ACTUAL["cuenta"] = None
        if turno:
            noche.sumar(cuenta)
        _poner(id, consultas=t["consultas"] + cuenta["consultas"], tokens=t["tokens"] + cuenta["tokens"], usd=t["usd"] + cuenta["usd"],
               segundos=t["segundos"] + time.time() - ACTUAL["desde"])
    if fin:
        if ACTUAL["turno"].is_set():  # se detuvo durante la revisión
            cambiar(id, ACTUAL["motivo"] or "en espera", "Detenida durante la revisión.")
            avisar = False
        elif not fin["error"]:
            cambiar(id, "terminada", fin["evaluacion"] or "Terminada.", fin=time.time(), **fin)
        elif fin["intentos"] < maximo:
            cambiar(id, "en espera", f"Falló el intento {fin['intentos']} de {maximo}: {fin['error'][:200]}", proximo=time.time() + 20 * 3 ** (fin["intentos"] - 1), **fin)
            avisar = False
        else:
            cambiar(id, "por revisar" if humano else "falló", fin["error"][:300], fin=time.time(), **fin)
    ACTUAL.update(id=None, turno=None, fase="", motivo="", proveedor="")
    bus.tocar()
    objetivos.actualizar(t["objetivo"])
    f = tarea(id)
    if f.get("proyecto") and f["estado"] in ("terminada", "por revisar", "falló", "por autorizar"):  # la respuesta, también en el chat técnico
        memoria.guardar_mensaje("assistant", (json.loads(f["permiso"])["pregunta"] if f["estado"] == "por autorizar" else (f["resultado"] or "") + (f"\n\n{f['error']}" if f["error"] else "")) or f["estado"], f"dev:{f['proyecto']}", f["proveedor"] or "")
    if avisar and not t["objetivo"]:  # las de un objetivo se cuentan juntas al final
        avisos.avisar(f"{a['nombre']}: tarea {f['estado']}", f["titulo"][:100], "normal", "agentes")


def quieto():
    """No compite con el juego ni desobedece la parada."""
    return config()["parada"] or config()["perfil"] == "gaming"


def vuelta():
    """Una vuelta del trabajador. Devuelve si hizo algo."""
    from . import noche, objetivos
    noche.reloj()
    if quieto():
        return False
    if objetivos.planificar_pendiente():
        return True
    t = siguiente()
    if t:
        trabajar(t["id"])
    return bool(t)


def bucle():
    while True:
        try:
            hizo = vuelta()
        except Exception as e:  # el trabajador nunca muere por una tarea
            memoria.registrar("agentes", "", "falló", repr(e), "sistema")
            hizo = False
        if not hizo:
            _despertar.wait(5)
        _despertar.clear()
