"""Bus de eventos: valida, elimina duplicados, limita la frecuencia y reparte. Un evento nunca ejecuta órdenes."""
import json, queue, re, threading, time, uuid
from . import memoria

PRIORIDADES = ("baja", "normal", "alta", "urgente")
MAX_DATOS, MAX_POR_MINUTO = 8000, 120
_oyentes, _vistos, _ritmo, _candado = [], {}, {}, threading.Lock()
_cola = queue.Queue(maxsize=1000)


_version, _cambio = [0], threading.Condition()


def tocar():
    """Algo que se ve en pantalla cambió: despierta a quien esté esperando."""
    with _cambio:
        _version[0] += 1
        _cambio.notify_all()


def esperar(desde, limite=20):
    """Bloquea hasta que haya algo más nuevo que «desde». Así la interfaz no pregunta sin parar."""
    with _cambio:
        _cambio.wait_for(lambda: _version[0] != desde, limite)
        return _version[0]


class Rechazado(ValueError):
    pass


def iniciar():
    with memoria.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS eventos(id TEXT PRIMARY KEY, ts REAL, modulo TEXT, tipo TEXT, datos TEXT, prioridad TEXT, correlacion TEXT)")
        c.execute("DELETE FROM eventos WHERE ts < ?", (time.time() - 14 * 86400,))


def escuchar(f):
    _oyentes.append(f)


def publicar(modulo, tipo, datos=None, prioridad="normal", correlacion="", id=None, guardar=True):
    """Devuelve el evento, o None si ya se había recibido."""
    datos = datos or {}
    id = id or uuid.uuid4().hex
    if not isinstance(datos, dict) or len(json.dumps(datos)) > MAX_DATOS:
        raise Rechazado("datos no válidos")
    if not isinstance(tipo, str) or not re.fullmatch(r"[a-z_]{1,40}", tipo) or prioridad not in PRIORIDADES:
        raise Rechazado("tipo o prioridad no válidos")
    if not isinstance(id, str) or not re.fullmatch(r"[\w-]{8,64}", id) or not isinstance(correlacion, str) or len(correlacion) > 64:
        raise Rechazado("identificador no válido")
    ahora = time.time()
    with _candado:
        if id in _vistos:
            return None
        ventana = [t for t in _ritmo.get(modulo, []) if t > ahora - 60]
        if len(ventana) >= MAX_POR_MINUTO:
            raise Rechazado("demasiados eventos por minuto")
        _ritmo[modulo] = ventana + [ahora]
        _vistos[id] = ahora
        if len(_vistos) > 5000:
            for k in sorted(_vistos, key=_vistos.get)[:2500]:
                del _vistos[k]
    ev = {"id": id, "ts": ahora, "modulo": modulo, "tipo": tipo, "datos": datos, "prioridad": prioridad, "correlacion": correlacion}
    if guardar:
        with memoria.db() as c:
            c.execute("INSERT OR IGNORE INTO eventos VALUES(?,?,?,?,?,?,?)",
                      (id, ahora, modulo, tipo, json.dumps(datos, ensure_ascii=False), prioridad, correlacion))
    if guardar:
        tocar()
    try:
        _cola.put_nowait(ev)
    except queue.Full:
        raise Rechazado("cola llena")
    return ev


def repartir(ev):
    for f in _oyentes:
        try:
            f(ev)
        except Exception as e:  # un oyente que falla no detiene a los demás
            memoria.registrar("evento", ev["tipo"], "falló", repr(e), ev["modulo"])


def bucle():
    while True:
        repartir(_cola.get())


def vaciar():
    """Para pruebas: reparte lo pendiente en este hilo."""
    while not _cola.empty():
        repartir(_cola.get())


def de(correlacion, n=80):
    with memoria.db() as c:
        return [{**dict(f), "datos": json.loads(f["datos"])} for f in c.execute("SELECT * FROM eventos WHERE correlacion=? ORDER BY ts DESC LIMIT ?", (correlacion, n))]


def recientes(n=60, desde=0):
    with memoria.db() as c:
        return [{**dict(f), "datos": json.loads(f["datos"])} for f in
                c.execute("SELECT * FROM eventos WHERE ts>? ORDER BY ts DESC LIMIT ?", (desde, n))]
