"""TV Box con Android en la red de casa, por ADB ya autorizado en su pantalla. Sin root y sin instalar nada en él.
Se reconoce por su número de serie: el router puede cambiarle la dirección, y otra caja con ADB no debe recibir las órdenes."""
import ipaddress, re, shlex, shutil, subprocess, threading, time, urllib.parse
from pathlib import Path
from .base import BASE, LOCK, WIN, config, plain, set_config

PC_SIN_VENTANA = 0x08000000 if WIN else 0
_uno = threading.RLock()
APPS = {  # nombre hablado -> paquetes posibles, por orden de preferencia
    "youtube": ("org.smarttube.stable", "com.google.android.youtube.tv"), "smarttube": ("org.smarttube.stable",), "stremio": ("com.stremio.one",),
    "spotify": ("com.spotify.tv.android",), "netflix": ("com.netflix.ninja", "com.netflix.mediaclient"), "hbo": ("com.wbd.stream",), "hbo max": ("com.wbd.stream",),
    "max": ("com.wbd.stream",), "prime video": ("com.amazon.amazonvideo.livingroom",), "prime": ("com.amazon.amazonvideo.livingroom",),
    "disney": ("com.disney.disneyplus",), "disney plus": ("com.disney.disneyplus",), "twitch": ("com.fgl27.twitch", "tv.twitch.android.app"), "vlc": ("org.videolan.vlc",),
    "kodi": ("org.xbmc.kodi",), "crunchyroll": ("com.crunchyroll.crunchyroid",), "pluto": ("tv.pluto.android",), "pluto tv": ("tv.pluto.android",),
    "moonlight": ("com.limelight",), "geforce now": ("com.nvidia.geforcenow",), "retroarch": ("com.retroarch",), "navegador": ("com.phlox.tvwebbrowser",),
    "localsend": ("org.localsend.localsend_app",), "ajustes": ("com.android.tv.settings", "com.android.settings"), "bluetooth": ("com.h96.btatajo",)}
TECLAS = {"inicio": 3, "atras": 4, "arriba": 19, "abajo": 20, "izquierda": 21, "derecha": 22, "ok": 23, "pausa": 85, "siguiente": 87, "anterior": 88, "silenciar": 164}


class SinTV(RuntimeError):
    pass


def programa():
    propio = BASE / "modulos" / "cyberhud" / "adb" / "adb.exe"
    p = config()["tv"].get("adb") or (str(propio) if propio.is_file() else shutil.which("adb"))
    if p and Path(p).is_file():
        return p
    for r in ("Downloads/Herramientas/platform-tools-latest-windows/platform-tools", "AppData/Local/Android/Sdk/platform-tools"):
        if (f := Path.home() / r / "adb.exe").is_file():
            return str(f)
    raise SinTV("falta el programa adb en este PC.")


def _servidor():
    # aparte y sin tuberías: el servicio de adb queda abierto y, si heredara la salida, la lectura no terminaría nunca
    subprocess.run([programa(), "start-server"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, creationflags=PC_SIN_VENTANA)


def adb(*args, espera=8):
    try:
        r = subprocess.run([programa(), *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=espera, creationflags=PC_SIN_VENTANA)
    except subprocess.TimeoutExpired:
        raise SinTV("el TV Box no responde. Comprueba que esté encendido y con red.") from None
    return (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def anunciados():
    """{serie: ip:puerto} de los aparatos con ADB que se anuncian en la red."""
    out = {}
    for serie, ip, puerto in re.findall(r"^adb-(\w+)\S*\s+_adb\._tcp\.?\s+([\d.]+):(\d+)", adb("mdns", "services"), re.M):
        if ipaddress.ip_address(ip).is_private:
            out[serie] = f"{ip}:{puerto}"
    return out


def _es(destino, serie):
    r = adb("connect", destino, espera=6)
    if "unauthorized" in r or "authenticate" in r:
        raise SinTV("el TV Box pide permiso: acepta «Permitir depuración» en su pantalla.")
    return "connected" in r and adb("-s", destino, "shell", "getprop ro.serialno", espera=5) == serie


def conectar():
    """Dirección comprobada del TV Box de siempre. La primera vez adopta el único que haya en la red."""
    with _uno:
        _servidor()
        tv = config()["tv"]
        serie, destino = tv.get("serie"), tv.get("destino")
        if serie and destino:
            try:
                if _es(destino, serie):
                    return destino
            except SinTV as e:
                if "permiso" in str(e):
                    raise
        for _ in range(4):
            vistos = anunciados()
            if serie and serie in vistos or not serie and vistos:
                break
            time.sleep(1)
        if not serie:
            if len(vistos) != 1:
                raise SinTV("no encuentro el TV Box en la red." if not vistos else "hay varios aparatos con ADB en la red y no sé cuál es tu TV Box.")
            serie = next(iter(vistos))
        if serie not in vistos or not _es(vistos[serie], serie):
            raise SinTV("no encuentro el TV Box en la red. Comprueba que esté encendido y en la misma Wi-Fi.")
        with LOCK:
            set_config(tv={**config()["tv"], "serie": serie, "destino": vistos[serie]})
        return vistos[serie]


def orden(*args, espera=8):
    """Ejecuta en el TV Box. Cada argumento va entre comillas: el texto del usuario nunca se interpreta como una orden."""
    return adb("-s", conectar(), "shell", shlex.join(str(a) for a in args), espera=espera)


def _despierto():
    return "mWakefulness=Awake" in orden("dumpsys", "power")


def _al_frente():
    m = re.search(r"ResumedActivity.*?\s([\w.]+)/", orden("dumpsys", "activity", "activities"))
    return m[1] if m else ""


def _hasta(f, segundos=5):
    fin = time.time() + segundos
    while time.time() < fin:
        if f():
            return True
        time.sleep(.5)
    return False


def _nombre(paquete):
    return next((n.capitalize() for n, ps in APPS.items() if paquete in ps), paquete)


def _volumen():
    m = re.search(r"volume is (\d+) in range \[(\d+)\.\.(\d+)\]", orden("cmd", "media_session", "volume", "--stream", 3, "--get"))
    if not m:
        raise SinTV("el TV Box no me dice su volumen.")
    return int(m[1]), int(m[3])


def control(accion, nivel=None):
    if accion in ("encender", "apagar"):
        orden("input", "keyevent", 224 if accion == "encender" else 223)
        if _hasta(lambda: _despierto() == (accion == "encender")):
            return "Tele encendida." if accion == "encender" else "Tele apagada."
        return f"Envié la orden de {accion}, pero el TV Box no lo ha confirmado."
    if accion in ("subir", "bajar", "fijar"):
        v, tope = _volumen()
        if accion == "fijar" and (nivel is None or not 0 <= float(nivel) <= 100):
            raise ValueError("el volumen va de 0 a 100.")
        n = round(float(nivel) * tope / 100) if accion == "fijar" else max(0, min(tope, v + (2 if accion == "subir" else -2)))
        orden("cmd", "media_session", "volume", "--stream", 3, "--set", n)
        return f"Volumen de la tele al {round(100 * _volumen()[0] / tope)} %."
    if accion == "reiniciar":
        orden("reboot")
        return "El TV Box se está reiniciando. Tardará un par de minutos."
    orden("input", "keyevent", TECLAS[accion])
    return "Hecho."


def _paquete(nombre):
    q = re.sub(r"[^a-z0-9 ]", "", plain(nombre).replace("+", " plus")).strip()
    puestos = set(re.findall(r"^package:(\S+)", orden("pm", "list", "packages"), re.M))
    return next((p for p in APPS.get(q, ()) if p in puestos), None)


def _lanzar(*args, paquete):
    if not _despierto():
        orden("input", "keyevent", 224)
    r = orden("am", "start", *args)
    if "Error" in r or "Exception" in r:
        raise SinTV("el TV Box no pudo abrirlo.")
    return _hasta(lambda: _al_frente() == paquete, 8)


def abrir(app):
    p = _paquete(app)
    if not p:
        raise LookupError(f"no encuentro {app} en el TV Box.")
    for categoria in ("LEANBACK_LAUNCHER", "LAUNCHER"):
        r = orden("cmd", "package", "resolve-activity", "--brief", "-a", "android.intent.action.MAIN", "-c", "android.intent.category." + categoria, p).splitlines()
        if r and r[-1].startswith(p + "/"):
            listo = _lanzar("-n", r[-1], paquete=p)
            return f"{app} está en la tele." if listo else f"Pedí abrir {app}, pero todavía no aparece en la tele."
    raise LookupError(f"{app} no se puede abrir desde fuera.")


def buscar(texto):
    p = _paquete("youtube")
    if not p:
        raise LookupError("no encuentro YouTube en el TV Box.")
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(texto)
    listo = _lanzar("-a", "android.intent.action.VIEW", "-d", url, "-p", p, paquete=p)
    return f"Buscando {texto} en la tele." if listo else "Envié la búsqueda, pero todavía no aparece en la tele."


def poner(texto):
    """«Pon X en la tele»: si X es una app instalada, la abre; si no, lo busca en YouTube."""
    return abrir(texto) if _paquete(texto) else buscar(texto)


VIDEO = re.compile(r"https://www\.youtube\.com/(?:watch\?v=[\w-]{11}|playlist\?list=[\w-]{2,64})")


def video(url):
    p = _paquete("youtube")
    if not p or not VIDEO.fullmatch(url):
        raise LookupError("no puedo abrir ese video en el TV Box.")
    return "El video está en la tele." if _lanzar("-a", "android.intent.action.VIEW", "-d", url, "-p", p, paquete=p) else "Envié el video, pero todavía no aparece en la tele."


# ---------- app propia (CyberHUD) ----------
TUNEL = "tcp:8791"  # dentro del TV Box; la app siempre llama ahí


def tunel(puerto):
    """El TV Box entra al PC por la conexión ADB ya autorizada: no se abre ningún puerto a la red."""
    d = conectar()
    r = adb("-s", d, "reverse", TUNEL, f"tcp:{puerto}")
    if "error" in r.lower():
        raise SinTV("no pude preparar la conexión con el TV Box.")
    return d


def mantener_tunel(puerto):
    """Repone el túnel si se perdió. Devuelve si la pantalla está encendida."""
    d = config()["tv"].get("destino")
    if not d:
        raise SinTV("el TV Box no está vinculado.")
    if f"{TUNEL} tcp:{puerto}" not in adb("-s", d, "reverse", "--list", espera=5):
        d = tunel(puerto)
    return "mWakefulness=Awake" in adb("-s", d, "shell", "dumpsys power | grep mWakefulness=", espera=5)


def instalada(paquete):
    return f"package:{paquete}" in orden("pm", "list", "packages", paquete).split()


def instalar(apk):
    r = adb("-s", conectar(), "install", "-r", str(apk), espera=90)
    if "Success" not in r:
        raise SinTV("el TV Box no aceptó la app: " + r[-120:])


def lanzar_app(componente, paquete):
    return _lanzar("-n", componente, paquete=paquete)


def quitar_app(paquete):
    if _al_frente() != paquete:
        return False
    orden("input", "keyevent", TECLAS["inicio"])
    return _hasta(lambda: _al_frente() != paquete)


def estado():
    v, tope = _volumen()
    if not _despierto():
        return "El TV Box está conectado, con la pantalla apagada."
    return f"El TV Box está encendido, con {_nombre(_al_frente())} en pantalla y el volumen al {round(100 * v / tope)} %."
