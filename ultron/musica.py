"""YouTube Music. La página vive en la aplicación de escritorio; aquí solo se le dejan órdenes y se espera su respuesta real."""
import threading, time

ORDEN = {"n": int(time.time()), "accion": "", "texto": "", "ts": 0.0}
ESTADO = {"abierta": False, "titulo": "", "artista": "", "aviso": "", "sonando": False, "hecha": 0, "ok": True, "texto": "", "ts": 0.0}
ACCIONES = ("abrir", "poner", "pausa", "siguiente", "anterior", "cerrar")
_turno, _cambio = threading.Lock(), threading.Condition()


def recibir(d):
    """Lo que informa la aplicación. «hecha» solo viene cuando terminó una orden."""
    with _cambio:
        for k in ("abierta", "sonando"):
            ESTADO[k] = bool(d.get(k))
        for k in ("titulo", "artista", "aviso"):
            ESTADO[k] = str(d.get(k) or "")[:300]
        ESTADO["ts"] = time.time()
        if "hecha" in d:
            ESTADO.update(hecha=int(d["hecha"]), ok=bool(d.get("ok")), texto=str(d.get("texto") or "")[:400])
        _cambio.notify_all()


def disponible():
    return time.time() - ESTADO["ts"] < 12


def vista():
    return {k: ESTADO[k] for k in ("abierta", "titulo", "artista", "aviso", "sonando")} | {"disponible": disponible(), "orden": dict(ORDEN) if ORDEN["accion"] else None}


def controlar(accion, texto="", espera=45):
    texto = str(texto or "").strip()[:400]
    if accion not in ACCIONES:
        raise ValueError("No conozco esa orden de música.")
    if accion == "poner" and not texto:
        raise ValueError("Dime qué canción o artista quieres.")
    if not disponible():
        raise ValueError("YouTube Music necesita la aplicación ULTRON PRIME abierta, aunque sea en la bandeja.")
    with _turno:
        ORDEN.update(accion=accion, texto=texto, ts=time.time(), n=ORDEN["n"] + 1)
        n, fin = ORDEN["n"], time.time() + espera
        with _cambio:
            while ESTADO["hecha"] < n:
                if not _cambio.wait(max(0, fin - time.time())) and time.time() >= fin:
                    raise ValueError("YouTube Music no respondió a tiempo. Mira la sección Música.")
            if not ESTADO["ok"]:
                raise ValueError(ESTADO["texto"] or "YouTube Music no pudo hacerlo.")
            return ESTADO["texto"]
