"""IA local (llama.cpp): ULTRON la enciende al necesitarla y la apaga sola. Nunca convive con una partida de League: ocupa casi toda la memoria."""
import http.client, json, os, select, subprocess, threading, time, urllib.error, urllib.request
from pathlib import Path
from . import memoria
from .base import DATA, WIN, carpeta_modelos, config, load, save, set_config

PUERTO = 8080
MODELOS = {"normal": "Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf", "libre": "Qwen4-35B-A3B-abliterated-UD-Q2_K_XL-00001-of-00002.gguf"}
NOMBRES = {"normal": "normal", "libre": "sin restricciones"}
LEAGUE = {"league of legends.exe"}   # la partida; el cliente abierto no estorba, y si falta memoria lo dice MINIMO_LIBRE
MINIMO_LIBRE = 8 << 30   # con menos, Windows empieza a usar el disco y se congela todo
INACTIVA = 600           # segundos sin uso antes de apagarla
E = {"proc": None, "modelo": "", "uso": 0.0, "error": "", "ocupada": "", "encendiendo": False, "cortar": False, "de": "", "ceder": False, "vision": False, "prestada": False}
_encender, _pedir = threading.RLock(), threading.Lock()


class NoPuede(Exception):
    pass


class Cedida(NoPuede):
    """Un agente soltó la IA porque el usuario la necesita ahora."""


def carpeta():
    return Path(os.environ.get("ULTRON_IA_LOCAL") or config().get("ia_local", {}).get("carpeta") or carpeta_modelos() / "IA")


def libre():
    """La charla usa el modelo sin restricciones. Solo lo elige el usuario."""
    return config().get("ia_local", {}).get("charla") == "libre"


def archivo(cual):
    return carpeta() / "modelo" / MODELOS[cual]


def orden(cual):
    c = carpeta()
    return [str(c / "llama.cpp" / "llama-server.exe"), "-m", str(archivo(cual)), "--host", "127.0.0.1", "--port", str(PUERTO),
            "-c", "32768", "-np", "1", "--load-mode", "mmap", "--lazy-mode", "on", "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0.0"]


def proyector():
    """El complemento que convierte una imagen en algo que el modelo entiende, o None."""
    return next(iter(sorted((carpeta() / "modelo").glob("mmproj*.gguf"))), None)


def _get(ruta):
    with urllib.request.urlopen(f"http://127.0.0.1:{PUERTO}{ruta}", timeout=2) as r:
        return json.load(r)


def _abierta():
    """Qué modelo atiende el puerto ahora: normal, libre, "" si no hay nada. Otro programa en ese puerto es un error."""
    try:
        id = str(_get("/v1/models")["data"][0]["id"])
    except urllib.error.HTTPError as e:
        if e.code == 503:
            return "cargando"
        raise NoPuede(f"otro programa usa el puerto {PUERTO}")
    except OSError:
        return ""
    except (ValueError, KeyError, IndexError, TypeError):
        raise NoPuede(f"otro programa usa el puerto {PUERTO}")
    for k, v in MODELOS.items():
        if id.endswith(v):
            return k
    raise NoPuede("hay otra IA abierta en este PC")


def _ve():
    """Si el servidor abierto admite imágenes, según él mismo."""
    try:
        return bool((_get("/props").get("modalities") or {}).get("vision"))
    except (OSError, ValueError, AttributeError):
        return False


def viva():
    return E["proc"] is not None and E["proc"].poll() is None


def _procesos(frescos=False):
    from . import contexto
    return contexto.procesos() if frescos else contexto.ESTADO["procesos"]


def puede(cual="normal"):
    """(sí/no, motivo) sin encender nada."""
    if not (carpeta() / "llama.cpp" / "llama-server.exe").is_file() or not archivo(cual).is_file():
        return False, "no está instalada; puedes instalarla en Modelos"
    if LEAGUE & _procesos():
        return False, "hay una partida de League en marcha y no cabe en la memoria a la vez"
    if E["ocupada"]:
        return False, "está ocupada " + E["ocupada"]
    return True, "encendida" if viva() and E["modelo"] == cual else "se enciende sola al usarla"


def encender(cual="normal", vision=False):
    """vision: con el complemento de imágenes, que gasta 1 GB más. Solo se carga al necesitarlo y se queda hasta que se apague."""
    with _encender:
        if E["prestada"]:   # Fooocus está usando la memoria: dos modelos pesados a la vez no caben
            raise NoPuede("Image Studio está usando la memoria; vuelvo al terminar la edición")
        hay = _abierta()
        if viva() and hay == cual and (E["vision"] or not vision):
            return
        if hay and not viva():  # la abrió el usuario con su .bat: se usa si es la correcta, pero no se cierra
            if hay == cual:
                if vision and not _ve():
                    raise NoPuede("la IA que abriste aparte no tiene el complemento de imágenes. Ciérrala para que ULTRON use la suya")
                E["modelo"] = cual
                return
            raise NoPuede("ya tienes abierta otra IA en una ventana aparte. Ciérrala para que ULTRON use la suya")
        if LEAGUE & _procesos(True):
            raise NoPuede("hay una partida de League en marcha y no cabe en la memoria a la vez")
        if not archivo(cual).is_file():
            raise NoPuede("no está instalada; puedes instalarla en Modelos")
        apagar()
        import psutil
        if psutil.virtual_memory().available < MINIMO_LIBRE:
            raise NoPuede(f"solo hay {psutil.virtual_memory().available / 2**30:.0f} GB de memoria libre y necesita al menos {MINIMO_LIBRE >> 30}. Cierra algún programa")
        ojo = proyector() if vision else None
        if vision and not ojo:
            raise NoPuede("falta el complemento de imágenes")
        E.update(encendiendo=True, error="", modelo=cual, uso=time.time(), vision=bool(ojo))
        try:
            with open(DATA / "ia_local.log", "wb") as registro:
                E["proc"] = subprocess.Popen(orden(cual) + (["--mmproj", str(ojo), "--no-mmproj-offload"] if ojo else []), cwd=carpeta() if carpeta().is_dir() else None, stdin=subprocess.DEVNULL, stdout=registro, stderr=registro, creationflags=0x08000000 if WIN else 0)
            save("ia_local_viva.json", {"pid": E["proc"].pid})
            fin = time.time() + 180
            while time.time() < fin:
                if not viva():
                    raise NoPuede("se cerró al arrancar. Mira ia_local.log en los datos de ULTRON")
                if _abierta() == cual:
                    memoria.registrar("ia_local", cual, "encendida", "", "sistema")
                    return
                time.sleep(.4)
            raise NoPuede("tardó demasiado en arrancar")
        except (NoPuede, OSError) as e:
            E["error"] = str(e)
            apagar()
            raise NoPuede(str(e))
        finally:
            E["encendiendo"] = False


def apagar(motivo=""):
    """Cierra solo la que encendió ULTRON."""
    p, E["proc"] = E["proc"], None
    if p is None or p.poll() is not None:
        return False
    if motivo:
        interrumpir()
    p.terminate()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()
    save("ia_local_viva.json", {})
    if motivo:
        memoria.registrar("ia_local", E["modelo"], "apagada", motivo, "sistema")
    return True


def interrumpir():
    """Corta la respuesta en curso; el servidor deja de generar al perder la conexión."""
    E["cortar"] = True


def pedir(cual, cuerpo, limite=280, de="usuario", vision=False):
    """Una consulta al modelo. Lo enciende si hace falta. Si la está usando un agente, el usuario pasa primero."""
    if de == "usuario" and E["de"] == "agente":
        E["ceder"] = True
        interrumpir()
    with _pedir:
        E.update(cortar=False, ceder=False, de=de)
        encender(cual, vision)
        if E["cortar"]:
            raise NoPuede("detenida")
        E["uso"] = time.time() + limite  # mientras responde no cuenta como inactiva
        c = http.client.HTTPConnection("127.0.0.1", PUERTO, timeout=limite)
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"})
            fin = time.time() + limite
            while not select.select([c.sock], [], [], .25)[0]:  # la respuesta llega entera al final; mientras, se puede cortar
                if E["cortar"]:
                    raise Cedida("cedió el paso") if E["ceder"] else NoPuede("detenida")
                if time.time() > fin:
                    raise TimeoutError
            r = c.getresponse()
            d = json.loads(r.read() or b"{}")
            if r.status != 200:
                raise NoPuede(f"error {r.status}: {str((d.get('error') or {}).get('message', ''))[:200]}")
            return d
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise NoPuede("tardó demasiado en responder" if isinstance(e, TimeoutError) else "se cortó la respuesta")
        finally:
            c.close()
            E.update(uso=time.time(), de="")


def vigilar():
    if not viva():
        return
    if LEAGUE & _procesos():
        apagar("empezó una partida de League")
    elif not E["encendiendo"] and not E["ocupada"] and time.time() - E["uso"] > INACTIVA:
        apagar("sin uso")


def limpiar_huerfana():
    """Si el núcleo se cayó, su servidor sigue ocupando la memoria."""
    pid = load("ia_local_viva.json", {}).get("pid")
    import psutil
    try:
        p = psutil.Process(pid) if pid else None
        if p and p.name().lower() == "llama-server.exe":  # el pid podría ser ya de otro programa
            p.terminate()
    except psutil.Error:
        pass
    save("ia_local_viva.json", {})


def iniciar():
    def bucle():
        while True:
            try:
                vigilar()
            except Exception as e:
                E["error"] = str(e)
            time.sleep(3)
    limpiar_huerfana()
    threading.Thread(target=bucle, daemon=True).start()


# ---------- órdenes ----------
def control(encender_):
    if encender_:
        cual = "libre" if libre() else "normal"
        ok, motivo = puede(cual)
        if not ok:
            raise NoPuede(motivo)
        encender(cual)
        return f"La IA local está encendida, modelo {NOMBRES[cual]}. Se apagará sola si no la usas."
    if apagar("orden del usuario"):
        return "Apagué la IA local y liberé su memoria."
    try:
        externa = _abierta()
    except NoPuede:
        externa = ""
    return "Esa IA la abriste tú en otra ventana; ciérrala desde ahí." if externa else "La IA local ya estaba apagada."


def elegir(modelo):
    from . import proveedores
    for p in ("qwen", "qwen_libre"):  # el usuario lo pide ahora: se vuelve a intentar sin esperar por un fallo anterior
        proveedores.PAUSA.pop(p, None)
    set_config(ia_local={**config().get("ia_local", {}), "charla": modelo})
    if modelo == "libre":
        return "Listo: conversarás con la IA sin restricciones. En este modo solo conversa; para que haga cosas, di «vuelve a la IA normal»."
    return "Listo: vuelvo a la IA normal, que también puede hacer acciones."


def estado():
    cual = "libre" if libre() else "normal"
    ok, motivo = puede(cual)
    return {"charla": cual, "ok": ok, "motivo": motivo, "viva": viva(), "encendiendo": E["encendiendo"], "modelo": E["modelo"] if viva() else "",
            "ocupada": E["ocupada"], "error": E["error"], "carpeta": str(carpeta()), "instalados": [k for k in MODELOS if archivo(k).is_file()]}
