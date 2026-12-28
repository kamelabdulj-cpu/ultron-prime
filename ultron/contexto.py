"""Contexto global: qué hay abierto, qué perfil está activo y qué ha pasado. Solo datos observados."""
import ctypes, threading, time
from . import auriculares, avisos, bus, modulos
from .base import WIN, config

ESTADO = {"procesos": set(), "ventana": "", "jugando": False, "listo": False}
JUEGO, CLIENTE = "league of legends.exe", "leagueclient.exe"


def procesos():
    try:
        import psutil
    except ImportError:
        return set()
    out = set()
    for p in psutil.process_iter():
        try:
            out.add(p.name().lower())
        except (OSError, psutil.Error):
            continue
    return out - {""}


def ventana():
    """Programa en primer plano. No lee el título, que puede contener información privada."""
    if not WIN:
        return ""
    try:
        import psutil
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = ctypes.c_void_p
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()), ctypes.byref(pid))
        return psutil.Process(pid.value).name() if pid.value else ""
    except Exception:
        return ""


def observar(ahora=None):
    """Compara con la observación anterior y publica los cambios."""
    antes, ESTADO["procesos"] = ESTADO["procesos"], ahora if ahora is not None else procesos()
    ESTADO["ventana"] = ventana()
    if not ESTADO["listo"]:
        antes, ESTADO["listo"] = ESTADO["procesos"] - {JUEGO}, True
    for p in ESTADO["procesos"] - antes:
        bus.publicar("nucleo", "proceso_abre", {"proceso": p}, "baja", guardar=p in (JUEGO, CLIENTE))
    for p in antes - ESTADO["procesos"]:
        bus.publicar("nucleo", "proceso_cierra", {"proceso": p}, "baja", guardar=p in (JUEGO, CLIENTE))
    jugando = JUEGO in ESTADO["procesos"]
    if jugando != ESTADO["jugando"]:
        ESTADO["jugando"] = jugando
        if jugando and config()["auto_gaming"] and config()["perfil"] == "normal":
            avisos.cambiar_perfil("gaming", previo="normal")
        if not jugando:
            avisos.avisar("Partida terminada", "Di «Tron, qué me perdí» para un resumen.", "normal", "nucleo", "fin-partida")
    # fuera del cambio de estado: la partida pudo acabar con ULTRON cerrado
    if not jugando and (previo := config().get("perfil_previo")):
        avisos.cambiar_perfil(previo)


def bucle():
    while True:
        try:
            observar()
            auriculares.revisar(jugando=ESTADO["jugando"])
        except Exception:
            pass  # el siguiente ciclo lo reintenta
        time.sleep(10 if ESTADO["jugando"] else 5)


def iniciar():
    threading.Thread(target=bucle, daemon=True).start()


def texto():
    out = [f"Perfil: {avisos.perfil()['nombre']}.", "El usuario está en una partida de League." if ESTADO["jugando"] else ""]
    if ESTADO["ventana"]:
        out.append(f"Programa en primer plano: {ESTADO['ventana']}.")
    out += [f"{m.m['nombre']}: {m.estado()}." for m in modulos.MODULOS.values()]
    return " ".join(x for x in out if x)
