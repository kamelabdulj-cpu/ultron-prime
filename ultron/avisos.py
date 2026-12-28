"""Notificaciones inteligentes y perfiles. Decide si interrumpir, hablar, agrupar o callar."""
import datetime as dt, time
from . import bus, memoria
from .base import config, set_config

NIVEL = {p: i for i, p in enumerate(bus.PRIORIDADES)}
# minima: prioridad desde la que se interrumpe. voz: desde cuál se lee en voz alta.
PERFILES = {
    "normal": {"nombre": "Normal", "minima": "normal", "voz": "alta", "breve": False, "animar": True},
    "gaming": {"nombre": "Gaming", "minima": "alta", "voz": "urgente", "breve": True, "animar": False},
    "trabajo": {"nombre": "Trabajo", "minima": "alta", "voz": "urgente", "breve": False, "animar": True},
    "concentracion": {"nombre": "Concentración", "minima": "urgente", "voz": "nunca", "breve": True, "animar": False},
    "descanso": {"nombre": "Descanso", "minima": "urgente", "voz": "nunca", "breve": False, "animar": True},
}


def iniciar():
    with memoria.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS avisos(id INTEGER PRIMARY KEY, ts REAL, origen TEXT, clave TEXT, titulo TEXT,
                     texto TEXT, prioridad TEXT, veces INTEGER, mostrar INTEGER, voz INTEGER, leido INTEGER)""")
        c.execute("DELETE FROM avisos WHERE ts < ?", (time.time() - 30 * 86400,))


def perfil():
    return PERFILES.get(config().get("perfil"), PERFILES["normal"])


def cambiar_perfil(nombre, previo=None):
    """previo: al que volverá solo al acabar la partida. En disco, para que un reinicio a mitad no deje el perfil Gaming puesto."""
    if nombre not in PERFILES:
        raise ValueError("Ese perfil no existe.")
    set_config(perfil=nombre, perfil_previo=previo)
    bus.publicar("nucleo", "perfil", {"perfil": nombre}, "baja")
    return f"Perfil {PERFILES[nombre]['nombre']} activado."


def _silencio(ahora):
    h = config().get("silencio") or {}
    if not h.get("activo"):
        return False
    a, b, t = h.get("desde", "23:00"), h.get("hasta", "07:00"), f"{ahora:%H:%M}"
    return a <= t < b if a < b else (t >= a or t < b)


def avisar(titulo, texto="", prioridad="normal", origen="nucleo", clave="", ahora=None):
    p, n = perfil(), NIVEL[prioridad]
    regla = (config().get("reglas_avisos") or {}).get(origen, "")  # "", "silenciar" o "siempre"
    minimo = NIVEL[p["minima"]]
    if _silencio(ahora or dt.datetime.now()):
        minimo = NIVEL["urgente"]
    mostrar = regla == "siempre" or (regla != "silenciar" and n >= minimo)
    voz = mostrar and bool(config().get("avisos_voz", True)) and p["voz"] != "nunca" and n >= NIVEL[p["voz"]]
    t = time.time()
    with memoria.db() as c:
        if clave:  # agrupa repeticiones del mismo asunto durante dos minutos
            f = c.execute("SELECT id FROM avisos WHERE origen=? AND clave=? AND leido=0 AND ts>?", (origen, clave, t - 120)).fetchone()
            if f:
                c.execute("UPDATE avisos SET ts=?, titulo=?, texto=?, veces=veces+1 WHERE id=?", (t, titulo, texto, f["id"]))
                return f["id"]
        return c.execute("INSERT INTO avisos(ts,origen,clave,titulo,texto,prioridad,veces,mostrar,voz,leido) VALUES(?,?,?,?,?,?,1,?,?,0)",
                         (t, origen, clave, titulo, texto, prioridad, int(mostrar), int(voz))).lastrowid


def listar(n=60, desde_id=0):
    with memoria.db() as c:
        return [dict(f) for f in c.execute("SELECT * FROM avisos WHERE id>? ORDER BY id DESC LIMIT ?", (desde_id, n))]


def leer(id=None):
    with memoria.db() as c:
        c.execute("UPDATE avisos SET leido=1" + (" WHERE id=?" if id else ""), (int(id),) if id else ())


def resumen(horas=4):
    """Lo ocurrido, a partir de registros reales."""
    desde = time.time() - horas * 3600
    ev = [e for e in bus.recientes(300, desde)][::-1]
    av = [a for a in listar(100) if a["ts"] > desde]
    ac = [a for a in memoria.actividad(200) if a["ts"] > desde]
    if not (ev or av or ac):
        return "No hay nada registrado en ese periodo."
    fallos = [a for a in ac if a["estado"] == "falló"]
    partidas = sum(e["tipo"] == "fase" and e["datos"].get("fase") == "InProgress" for e in ev)
    perdidos = [a for a in av if not a["mostrar"] and not a["leido"]]
    out = [f"En las últimas {horas:g} horas ejecuté {sum(a['estado'] == 'hecha' for a in ac)} acciones, con {len(fallos)} fallos."]
    if partidas:
        out.append(f"Empezaste {partidas} partida{'s' if partidas > 1 else ''} de League.")
    if perdidos:
        out.append("Avisos que silencié: " + "; ".join(f"{a['titulo']}" + (f" ({a['veces']} veces)" if a["veces"] > 1 else "") for a in perdidos[:6]) + ".")
    if fallos:
        out.append("Último fallo: " + fallos[0]["resultado"][:160])
    return " ".join(out)
