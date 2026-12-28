"""Acciones reales sobre el equipo. Procede de tron.py v1."""
import contextlib, ctypes, datetime as dt, json, os, re, shutil, subprocess, time
import urllib.parse, urllib.request, webbrowser
from pathlib import Path
from . import auriculares, dev, estudio, frases, local, memoria, modelos, musica, orden, tresd, tv, vision
from .base import DATA, LOCK, WIN, carpeta_trabajo, config, load, plain, save, set_config


def get_json(url):
    with urllib.request.urlopen(url, timeout=12) as r:
        return json.load(r)


# ---------- estado del equipo ----------
_cpu_last = None


def cpu_percent():
    global _cpu_last
    if WIN:
        idle, kern, user = (ctypes.c_ulonglong() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        now = (idle.value, kern.value + user.value)
    else:
        v = [int(x) for x in Path("/proc/stat").read_text().split("\n")[0].split()[1:]]
        now = (v[3], sum(v))
    with LOCK:
        last, _cpu_last = _cpu_last, now
    if not last or now[1] <= last[1]:
        return 0
    return max(0, min(100, round(100 * (1 - (now[0] - last[0]) / (now[1] - last[1])))))


def memory_percent():
    if WIN:
        class Mem(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in "abcdefg"]
        m = Mem()
        m.length = ctypes.sizeof(Mem)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.load
    d = dict(l.split(":") for l in Path("/proc/meminfo").read_text().strip().split("\n"))
    return round(100 * (1 - int(d["MemAvailable"].split()[0]) / int(d["MemTotal"].split()[0])))


def battery():
    if not WIN:
        return None
    class Power(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_ubyte), ("pct", ctypes.c_ubyte),
                    ("saver", ctypes.c_byte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    p = Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p))
    return p.pct if p.pct <= 100 else None


def stats():
    u = shutil.disk_usage(Path.home().anchor)
    return {"cpu": STATS_CPU["v"], "ram": memory_percent(), "disk": round(100 * u.used / u.total),
            "free_gb": round(u.free / 1e9), "battery": battery()}


STATS_CPU = {"v": 0}


def cpu_loop():
    while True:
        STATS_CPU["v"] = cpu_percent()
        time.sleep(2)


# ---------- acciones ----------
def need_windows():
    if not WIN:
        raise RuntimeError("Esa función solo está disponible en Windows.")


def system_status():
    s = stats()
    out = f"Procesador al {s['cpu']} %, memoria al {s['ram']} %, y quedan {s['free_gb']} gigas libres en el disco."
    return out + (f" Batería al {s['battery']} %." if s["battery"] is not None else "")


JUEGOS = ("steam", "com.epicgames.launcher", "uplay", "origin2", "link2ea", "battlenet", "goggalaxy", "roblox", "roblox-player")


def _lanza_juego(f):
    """Un .url de Steam o Epic. Los que llevan a páginas web u otros protocolos no cuentan como programas."""
    try:
        m = re.search(r"(?im)^URL=([a-z0-9.+-]+):", f.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return False
    return bool(m) and m[1].lower() in JUEGOS


def _nombre(t):
    """«R.E.P.O.» y «repo», «µTorrent» y «utorrent» son lo mismo."""
    t = re.sub(r"[.'’®™]", "", plain(t.replace("µ", "u").replace("μ", "u")))
    return " ".join(re.sub(r"[^a-z0-9+ñ]+", " ", t).split())


def app_index():
    """Accesos directos del menú Inicio y, si no están ahí, los del escritorio."""
    menu = [Path(r) / "Microsoft/Windows/Start Menu/Programs" for r in (os.environ.get("APPDATA"), os.environ.get("ProgramData")) if r]
    mesa = [Path.home() / "Desktop"] + ([Path(os.environ["PUBLIC"]) / "Desktop"] if os.environ.get("PUBLIC") else [])
    apps = {}
    for f in [*(f for r in menu for f in r.rglob("*")), *(f for r in mesa for f in r.glob("*"))]:
        s = f.suffix.lower()
        if (s == ".lnk" or s == ".url" and _lanza_juego(f)) and not re.search(r"uninstall|desinstalar", f.stem, re.I):
            apps.setdefault(_nombre(f.stem), str(f))
    return apps


_tienda = {"t": 0.0, "apps": {}}


def apps_tienda():
    """Programas de Microsoft Store (Spotify, Roblox...), que no tienen acceso directo. Consultarlos tarda, así que se recuerdan una hora."""
    if WIN and time.time() - _tienda["t"] > 3600:
        orden = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;Get-StartApps|?{$_.AppID -match '!'}|%{$_.AppID+'|'+$_.Name}"
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", orden], capture_output=True, timeout=15, creationflags=0x08000000)
            filas = [l.split("|", 1) for l in r.stdout.decode("utf-8", "replace").splitlines() if "|" in l]
            _tienda.update(t=time.time(), apps={_nombre(n): "shell:AppsFolder\\" + i for i, n in filas})
        except (OSError, subprocess.SubprocessError):
            pass  # se vuelve a intentar la próxima vez
    return _tienda["apps"]


def _parecido(q, apps):
    """El nombre más corto que contiene todas las palabras pedidas, cada una al principio de una palabra."""
    hits = [k for k in apps if all(re.search(r"\b" + re.escape(p), k) for p in q.split())]
    return min(hits, key=lambda k: (not k.startswith(q), "desktop" in apps[k].lower(), len(k)), default=None)


ALIAS = {"lol": "league of legends", "tft": "teamfight tactics", "gta": "grand theft auto", "aom": "age of mythology", "obs": "obs studio",
         "epic": "epic games launcher", "epic games": "epic games launcher", "chrome": "google chrome", "edge": "microsoft edge"}


def buscar_programa(nombre):
    """(nombre encontrado, destino) o None. Primero el nombre exacto; solo después, los parecidos."""
    q = _nombre(re.sub(r"^(?:(?:el|la|los|las|mi) )?(?:(?:juego|programa|aplicaci[oó]n|app) (?:de )?)?", "", nombre.strip(), flags=re.I))
    q = ALIAS.get(q, q)
    if len(q) < 2:
        return None
    menu = app_index()
    if q in menu:
        return q, menu[q]
    for apps in (apps_tienda(), menu):
        k = q if q in apps else _parecido(q, apps) if apps is menu else None
        if k:
            return k, apps[k]
    k = _parecido(q, apps_tienda())
    return (k, apps_tienda()[k]) if k else None


BUILTIN = {"calculadora": "calc.exe", "bloc de notas": "notepad.exe", "explorador": "explorer.exe",
           "explorador de archivos": "explorer.exe", "paint": "mspaint.exe",
           "administrador de tareas": "taskmgr.exe", "configuracion": "ms-settings:"}
SITES = {"youtube": "https://www.youtube.com", "gmail": "https://mail.google.com",
         "google": "https://www.google.com", "whatsapp": "https://web.whatsapp.com",
         "netflix": "https://www.netflix.com", "facebook": "https://www.facebook.com",
         "instagram": "https://www.instagram.com", "github": "https://github.com",
         "spotify": "https://open.spotify.com", "claude": "https://claude.ai"}


def open_app(name):
    q = re.sub(r"^(el|la|los|las|mi) ", "", plain(name))
    if WIN and q in BUILTIN:
        os.startfile(BUILTIN[q])
        return f"Abriendo {name}."
    hallado = buscar_programa(name) if WIN else None
    if hallado:
        os.startfile(hallado[1])
        return f"Abriendo {name if hallado[1].startswith('shell:') else Path(hallado[1]).stem}."
    if q in SITES:
        webbrowser.open(SITES[q])
        return f"Abriendo {name} en el navegador."
    raise LookupError(f"no encuentro ningún programa llamado {name}.")


# ---------- carpetas ----------
CARPETAS = {"descargas": "Downloads", "documentos": "Documents", "escritorio": "Desktop", "imagenes": "Pictures", "fotos": "Pictures",
            "videos": "Videos", "musica": "Music"}


def buscar_carpeta(nombre):
    """Carpeta conocida, o una con ese nombre dentro de Escritorio, Documentos o Descargas (dos niveles)."""
    q = _nombre(re.sub(r"^(?:(?:la|mi|mis|las|los|el) )?(?:carpeta (?:de )?)?(?:(?:la|mi|mis|las|los|el) )?", "", nombre.strip(), flags=re.I))
    if q in CARPETAS:
        return Path.home() / CARPETAS[q]
    if q in ("ultron", "trabajo", "capturas"):
        c = carpeta_trabajo() / ("capturas" if q == "capturas" else "")
        c.mkdir(exist_ok=True)
        return c
    if len(q) < 2:
        return None
    halladas = []
    for raiz in ("Desktop", "Documents", "Downloads"):
        for patron in ("*", "*/*"):
            for p in (Path.home() / raiz).glob(patron):
                with contextlib.suppress(OSError):
                    if q in _nombre(p.name) and p.name != "node_modules" and not p.name.startswith(".") and p.is_dir():
                        halladas.append((_nombre(p.name) != q, patron != "*", len(p.name), str(p)))
    return Path(min(halladas)[3]) if halladas else None


def open_folder(name):
    need_windows()
    if plain(name) in ("papelera", "la papelera", "papelera de reciclaje", "la papelera de reciclaje"):
        os.startfile("shell:RecycleBinFolder")
        return "Abriendo la papelera."
    c = buscar_carpeta(name)
    if not c or not c.is_dir():
        raise LookupError(f"no encuentro la carpeta {name}.")
    os.startfile(str(c))
    return f"Abriendo la carpeta {c.name}."


def ventanas(accion):
    need_windows()
    metodo = {"minimizar": "MinimizeAll", "restaurar": "UndoMinimizeALL"}[accion]
    subprocess.run(["powershell", "-NoProfile", "-Command", f"(New-Object -ComObject Shell.Application).{metodo}()"], check=True, timeout=15, creationflags=0x08000000)
    return "Ventanas minimizadas." if accion == "minimizar" else "Ventanas restauradas."


def open_url(url):
    if "://" not in url:
        url = "https://" + url
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return "Solo puedo abrir direcciones web."
    webbrowser.open(url)
    return "Página abierta."


def web_search(query, site="google"):
    base = "https://www.youtube.com/results?search_query=" if site == "youtube" else "https://www.google.com/search?q="
    webbrowser.open(base + urllib.parse.quote_plus(query))
    return f"Buscando {query}."


KEYS = {"pausa": 0xB3, "siguiente": 0xB0, "anterior": 0xB1}


@contextlib.contextmanager
def _altavoz():
    """Control de volumen de Windows (IAudioEndpointVolume). Entrega una función que llama a sus métodos por posición."""
    ole, creados = ctypes.windll.ole32, []

    def guid(t):
        b = (ctypes.c_ubyte * 16)()
        if ole.CLSIDFromString(ctypes.c_wchar_p(t), b):
            raise OSError("identificador de audio no válido")
        return b

    def metodo(obj, i, *args):
        tabla = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *(type(a) for a in args))(tabla[i])(obj, *args)

    def pedir(obj, i, *args):
        if metodo(obj, i, *args) < 0:
            raise RuntimeError("Windows no me deja controlar el volumen; comprueba que haya un altavoz conectado.")
    sal = lambda x: ctypes.cast(ctypes.byref(x), ctypes.c_void_p)
    puesto = ole.CoInitializeEx(None, 0) >= 0
    try:
        enum, disp, vol = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        if ole.CoCreateInstance(guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), None, 23, guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}"), ctypes.byref(enum)) < 0:
            raise RuntimeError("Windows no me da acceso al audio.")
        creados.append(enum)
        pedir(enum, 4, ctypes.c_int(0), ctypes.c_int(1), sal(disp))
        creados.append(disp)
        iid = guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        pedir(disp, 3, ctypes.cast(iid, ctypes.c_void_p), ctypes.c_ulong(23), ctypes.c_void_p(), sal(vol))
        creados.append(vol)
        yield lambda i, *a: pedir(vol, i, *a), sal
    finally:
        for o in reversed(creados):
            metodo(o, 2)  # Release
        if puesto:
            ole.CoUninitialize()


def volumen(accion="ver", nivel=None):
    """Lee o cambia el volumen general y devuelve el porcentaje resultante. No simula teclas."""
    with _altavoz() as (pedir, sal):
        v = ctypes.c_float()
        pedir(9, sal(v))
        actual = round(v.value * 100)
        if accion == "ver":
            return actual
        if accion in ("silenciar", "activar"):
            pedir(14, ctypes.c_int(accion == "silenciar"), ctypes.c_void_p())
            return actual
        nuevo = max(0, min(100, {"subir": actual + 10, "bajar": actual - 10}.get(accion, nivel)))
        pedir(7, ctypes.c_float(nuevo / 100), ctypes.c_void_p())
        if nuevo and accion != "bajar":
            pedir(14, ctypes.c_int(0), ctypes.c_void_p())
        return nuevo


def media(action, nivel=None):
    need_windows()
    if action in KEYS:
        ctypes.windll.user32.keybd_event(KEYS[action], 0, 0, 0)
        ctypes.windll.user32.keybd_event(KEYS[action], 0, 2, 0)
        return "Hecho."
    if action == "fijar" and (nivel is None or not 0 <= float(nivel) <= 100):
        raise ValueError("el volumen va de 0 a 100.")
    v = volumen(action, None if nivel is None else round(float(nivel)))
    return {"silenciar": "Sonido silenciado.", "activar": f"Sonido activado, al {v} %."}.get(action, f"Volumen al {v} %.")


def capturar(path):
    need_windows()
    script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              "$b=[Windows.Forms.SystemInformation]::VirtualScreen;"
              "$i=New-Object Drawing.Bitmap $b.Width,$b.Height;"
              "$g=[Drawing.Graphics]::FromImage($i);"
              "$g.CopyFromScreen($b.Location,[Drawing.Point]::Empty,$b.Size);"
              "$f=if($env:TRON_SHOT -like '*.jpg'){[Drawing.Imaging.ImageFormat]::Jpeg}else{[Drawing.Imaging.ImageFormat]::Png};$i.Save($env:TRON_SHOT,$f)")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=25,
                   env={**os.environ, "TRON_SHOT": str(path)}, creationflags=0x08000000)


def screenshot():
    folder = carpeta_trabajo() / "capturas"
    folder.mkdir(exist_ok=True)
    path = folder / f"captura_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
    capturar(path)
    return f"Captura guardada en la carpeta capturas: {path.name}."


def find_files(name):
    q, found, end = plain(name), [], time.time() + 8
    for folder in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"):
        for root, dirs, files in os.walk(Path.home() / folder):
            dirs[:] = [d for d in dirs if d not in ("node_modules", ".git")]
            found += [str(Path(root) / f) for f in files if q in plain(f)]
            if len(found) >= 8 or time.time() > end:
                break
        if len(found) >= 8 or time.time() > end:
            break
    return "Encontré:\n" + "\n".join(found[:8]) if found else f"No encontré archivos con el nombre {name}."


def weather(city="", dia="hoy"):
    city = city or config()["city"]
    g = get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=es&name=" + urllib.parse.quote(city))
    if not g.get("results"):
        return f"No encuentro la ciudad {city}."
    p = g["results"][0]
    c = get_json(f"https://api.open-meteo.com/v1/forecast?latitude={p['latitude']}&longitude={p['longitude']}"
                 "&current=temperature_2m,relative_humidity_2m,wind_speed_10m"
                 "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=auto&forecast_days=2")
    n, d = c["current"], c["daily"]
    if dia == "mañana":
        return (f"Mañana en {p['name']}, máxima de {round(d['temperature_2m_max'][1])}, mínima de {round(d['temperature_2m_min'][1])} "
                f"y {d['precipitation_probability_max'][1]} % de probabilidad de lluvia.")
    return (f"En {p['name']} hay {round(n['temperature_2m'])} grados y {n['relative_humidity_2m']} % de humedad. "
            f"Hoy, máxima de {round(d['temperature_2m_max'][0])}, mínima de {round(d['temperature_2m_min'][0])} "
            f"y {d['precipitation_probability_max'][0]} % de probabilidad de lluvia.")


def add_note(text):
    with LOCK:
        notes = load("notas.json", [])
        notes.append({"text": text, "date": f"{dt.datetime.now():%Y-%m-%d %H:%M}"})
        save("notas.json", notes)
    return "Nota guardada."


def list_notes():
    notes = load("notas.json", [])
    return "Tus últimas notas:\n" + "\n".join(n["text"] for n in notes[-8:]) if notes else "No tienes notas."


def add_reminder(text, minutes):
    minutes = float(minutes)
    if not 0 < minutes <= 525600:
        return "Ese plazo no es válido."
    with LOCK:
        r = load("recordatorios.json", [])
        r.append({"text": text, "due": time.time() + minutes * 60})
        save("recordatorios.json", r)
    return f"Te lo recordaré {frases.cuando(minutes)}: {text}."


def list_reminders():
    r = sorted(load("recordatorios.json", []), key=lambda x: x["due"])
    return "Tus recordatorios:\n" + "\n".join(f"{dt.datetime.fromtimestamp(x['due']):%d/%m a las %H:%M}: {x['text']}" for x in r[:10]) if r else "No tienes recordatorios."


def cancel_reminder(text):
    with LOCK:
        r = load("recordatorios.json", [])
        hits = [x for x in r if plain(text) in plain(x["text"])]
        if len(hits) != 1:
            raise LookupError(f"hay {len(hits)} recordatorios que dicen «{text}»; sé más concreto." if hits else f"no tienes ningún recordatorio de {text}.")
        save("recordatorios.json", [x for x in r if x is not hits[0]])
    return f"Recordatorio cancelado: {hits[0]['text']}."


def due_reminders():
    with LOCK:
        r = load("recordatorios.json", [])
        due = [x["text"] for x in r if x["due"] <= time.time()]
        if due:
            save("recordatorios.json", [x for x in r if x["due"] > time.time()])
    return due


def lock_pc():
    need_windows()
    ctypes.windll.user32.LockWorkStation()
    return "Equipo bloqueado."


def power(action, minutes=0):
    need_windows()
    if not 0 <= float(minutes) <= 1440:
        raise ValueError("el plazo máximo es de 24 horas.")
    seg = round(float(minutes) * 60) or 20
    if action == "cancelar":
        r = subprocess.run(["shutdown", "/a"], creationflags=0x08000000)
        return "Apagado cancelado." if r.returncode == 0 else "No había ningún apagado pendiente."
    subprocess.run(["shutdown", "/r" if action == "reiniciar" else "/s", "/t", str(seg)], check=True, creationflags=0x08000000)
    return f"Voy a {action} el equipo {frases.cuando(minutes) if minutes else 'en 20 segundos'}. Di «cancela el apagado» para detenerlo."


def recall(query):
    filas = memoria.buscar(query)
    return "\n".join(f"[{f['id']}] ({f['tipo']}) {f['texto']}" for f in filas) or "No recuerdo nada sobre eso."


# ---------- programas ----------
def procesos():
    import psutil
    grupos = {}
    for p in psutil.process_iter():
        try:
            nombre, rss = p.name(), p.memory_info().rss
        except (OSError, psutil.Error):
            continue
        g = grupos.setdefault(nombre, [0, 0])
        g[0] += rss
        g[1] += 1
    top = sorted(grupos.items(), key=lambda x: -x[1][0])[:10]
    return "Programas que más memoria usan: " + "; ".join(f"{n} {round(b / 1e6)} MB" + (f" en {c} procesos" if c > 1 else "") for n, (b, c) in top) + "."


INTOCABLES = {"explorer.exe", "csrss.exe", "winlogon.exe", "lsass.exe", "services.exe", "svchost.exe", "dwm.exe", "system", "wininit.exe",
              "smss.exe", "vgc.exe", "vgtray.exe", "ultron prime.exe", "python.exe", "pythonw.exe"}


def cerrar_programa(nombre):
    """Pide el cierre normal, como pulsar la X. No fuerza: el programa puede preguntar si guardar."""
    need_windows()
    import psutil
    q = plain(nombre).removesuffix(".exe")
    alias = {"calculadora": "calculatorapp", "bloc de notas": "notepad", "edge": "msedge", "google chrome": "chrome", "word": "winword"}.get(q, q)
    pids = {}
    for p in psutil.process_iter():
        try:
            if plain(p.name().removesuffix(".exe")) in (alias, q):
                pids[p.pid] = p.name()
        except (OSError, psutil.Error):
            continue
    if not pids:
        return f"No veo abierto {nombre}."
    if any(n.lower() in INTOCABLES for n in pids.values()):
        raise RuntimeError("Ese programa es necesario para Windows o para ULTRON y no lo cierro.")
    u, n = ctypes.windll.user32, 0
    tipo = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def ver(h, _):
        nonlocal n
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(ctypes.c_void_p(h)):
            u.PostMessageW(ctypes.c_void_p(h), 0x10, None, None)
            n += 1
        return True
    u.EnumWindows(tipo(ver), None)
    if not n:
        return f"{nombre} está en segundo plano y no tiene ventanas que cerrar."
    psutil.wait_procs([psutil.Process(p) for p in pids if psutil.pid_exists(p)], timeout=4)
    return f"Cerré {nombre}." if not any(psutil.pid_exists(p) for p in pids) else f"Pedí a {nombre} que se cierre; puede estar esperando a que guardes."


# ---------- carpeta de trabajo ----------
def _dentro(nombre):
    raiz = carpeta_trabajo().resolve()
    p = (raiz / nombre).resolve()
    if not p.is_relative_to(raiz) or p == raiz:
        raise ValueError("Solo puedo usar archivos de la carpeta de trabajo Documentos/ULTRON.")
    return p


def listar_archivos():
    raiz = carpeta_trabajo()
    f = [str(p.relative_to(raiz)) for p in sorted(raiz.rglob("*")) if p.is_file()][:100]
    return "\n".join(f) or "La carpeta de trabajo está vacía."


def leer_archivo(nombre):
    p = _dentro(nombre)
    if p.stat().st_size > 400_000:
        raise ValueError("El archivo es demasiado grande.")
    return p.read_text(encoding="utf-8", errors="replace")[:12000]


def escribir_archivo(nombre, contenido):
    p = _dentro(nombre)
    if p.suffix.lower() in (".exe", ".bat", ".cmd", ".ps1", ".vbs", ".lnk", ".scr", ".com", ".msi", ".reg", ".hta"):
        raise ValueError("Por seguridad no creo archivos ejecutables.")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():  # reversible: conserva la versión anterior
        c = carpeta_trabajo() / ".versiones"
        c.mkdir(exist_ok=True)
        (c / f"{dt.datetime.now():%Y%m%d-%H%M%S}_{p.name}").write_bytes(p.read_bytes())
    p.write_text(contenido, encoding="utf-8")
    return f"Guardado {p.name} en Documentos/ULTRON."


# ---------- información pública ----------
def _publica(url):
    import ipaddress, socket
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not u.hostname or u.port not in (None, 443):
        raise ValueError("Solo leo páginas https públicas.")
    for i in socket.getaddrinfo(u.hostname, 443):
        if not ipaddress.ip_address(i[4][0]).is_global:
            raise ValueError("Esa dirección no es pública.")


class _SinSalto(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _publica(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def leer_web(url):
    from html.parser import HTMLParser
    _publica(url)
    req = urllib.request.Request(url, headers={"User-Agent": "ULTRON-PRIME/3.0 (asistente personal)"})
    with urllib.request.build_opener(_SinSalto).open(req, timeout=15) as r:
        if "text/" not in r.headers.get("content-type", ""):
            raise ValueError("Esa dirección no es una página de texto.")
        bruto = r.read(1_500_000).decode(r.headers.get_content_charset() or "utf-8", "replace")

    class T(HTMLParser):
        fuera, out = 0, []

        def handle_starttag(self, t, a):
            self.fuera += t in ("script", "style", "nav", "footer", "svg", "noscript")

        def handle_endtag(self, t):
            self.fuera -= t in ("script", "style", "nav", "footer", "svg", "noscript") and self.fuera > 0

        def handle_data(self, d):
            if not self.fuera and d.strip():
                self.out.append(d.strip())
    t = T()
    t.out = []
    t.feed(bruto)
    return f"Fuente: {url}\n" + " ".join(t.out)[:7000]


def wikipedia(tema):
    q = urllib.parse.quote(tema)
    req = lambda u: get_json(urllib.request.Request(u, headers={"User-Agent": "ULTRON-PRIME/3.0 (asistente personal)"}))
    r = req(f"https://es.wikipedia.org/w/api.php?action=query&format=json&generator=search&gsrlimit=3&prop=extracts|info&inprop=url&exintro=1&explaintext=1&exlimit=3&gsrsearch={q}")
    p = sorted((r.get("query") or {}).get("pages", {}).values(), key=lambda x: x.get("index", 9))
    return "\n\n".join(f"{x['title']} ({x['fullurl']}): {x.get('extract', '')[:1500]}" for x in p) or "Wikipedia no tiene resultados."


# ---------- sistema ULTRON ----------
def contexto_actual():
    from . import contexto
    return contexto.texto()


def estado_modulos():
    from . import modulos
    return " ".join(f"{m.m['nombre']}: {m.estado()}." + (f" Error: {m.error}" if m.error else "") for m in modulos.MODULOS.values()) or "No hay módulos."


def encender_modulo(modulo, encender=True):
    from . import modulos
    modulos.activar(modulo, encender)
    return f"{modulos.MODULOS[modulo].m['nombre']} {'iniciado' if encender else 'detenido'}."


def modo_turbo(activo):
    set_config(turbo=bool(activo))
    return "Modo turbo activado: haré lo que pidas sin confirmaciones." if activo else "Modo turbo desactivado: volveré a confirmar lo delicado."


def cambiar_perfil(perfil):
    from . import avisos
    return avisos.cambiar_perfil(perfil)


def resumen_sesion(horas=4):
    from . import avisos
    return avisos.resumen(float(horas))


def pausar_automatizaciones(pausar):
    set_config(automatizaciones_pausadas=bool(pausar))
    return "Automatizaciones en pausa." if pausar else "Automatizaciones reanudadas."


def crear_automatizacion(nombre, disparador, valor="", acciones=(), perfil=""):
    from . import automatizaciones
    r = automatizaciones.crear({"nombre": nombre, "disparador": {"tipo": disparador, "valor": valor}, "perfil": perfil, "acciones": list(acciones)})
    return f"Preparé «{r['nombre']}» y quedó pausada. Revísala en Automatizaciones y actívala tú."


def delegar(agente, encargo):
    from . import agentes
    return f"Encargué la tarea {agentes.encargar(agente, encargo)} al agente {agentes.AGENTES[agente]['nombre']}. Te avisaré al terminar."


def crear_objetivo(texto, prioridad=1, noche=False):
    from . import objetivos
    id = objetivos.crear(texto, prioridad, noche)
    return f"Objetivo {id} recibido. Lo divido en tareas para los agentes{' y trabajarán en el turno de noche' if noche else ''}. Míralo en el Centro de Mando."


def estado_objetivos():
    from . import objetivos
    return objetivos.resumen()


def control_objetivo(numero, accion):
    from . import objetivos
    return objetivos.control(int(numero), accion)


def turno_noche(accion):
    from . import noche
    if accion == "empezar":
        noche.empezar(True)
        return "Empieza el turno de noche. Al terminar tendrás un informe."
    noche.detener()
    return "Detuve el turno de noche. Lo que faltaba queda guardado."


def _mejora(f):
    def hacer(**k):
        from . import mejora
        return getattr(mejora, f)(*k.values())
    return hacer


def _propio(f):
    def leer(**k):
        from . import autoconocimiento
        return getattr(autoconocimiento, f)(**k)
    return leer


def _pregunta_mejora(que):
    def pregunta(numero):
        from . import mejora
        m = mejora.ver(numero)
        return f"¿{que} la mejora {m['id']}, que cambia {m['archivo']}? Revisa antes el código en Mejoras."
    return pregunta


def diagnostico():
    from . import diagnostico as d
    f = [x for x in d.informe() if not x["ok"]]
    return "Todo funciona." if not f else "Encontré esto: " + " ".join(f"{x['nombre']}: {x['detalle']}." + (f" {x['solucion']}" if x.get("solucion") else "") for x in f)


def avisos_avisar(texto):
    from . import avisos
    avisos.avisar(texto[:120], "", "alta", "automatizaciones")
    return "Aviso enviado."


# ---------- catálogo ----------
S = {"type": "string"}


def tool(name, desc, fn, props=None, required=None, confirmar=None, lectura=False, usuario=False, autorizable=False, repetible=False):
    """confirmar: función que recibe los argumentos y devuelve la pregunta, o None si no hace falta.
    autorizable: si un agente la necesita, la tarea espera el sí del usuario en vez de fallar. repetible: ejecutarla otra vez tiene sentido."""
    props = props or {}
    return {"fn": fn, "confirmar": confirmar or (lambda **k: None), "lectura": lectura, "solo_usuario": usuario, "autorizable": autorizable, "repetible": repetible, "esquema": {
        "name": name, "description": desc, "input_schema": {
            "type": "object", "properties": props, "required": list(props) if required is None else required}}}


def _elige(*v):
    return {"type": "string", "enum": list(v)}


def hablar(activo):
    set_config(voz={**config()["voz"], "siempre": bool(activo), "muda": not activo})
    return "Desde ahora te respondo en voz alta. Di «cállate» cuando quieras silencio." if activo else "Me callo. Di «habla» cuando quieras oírme."


LISTA = [
    tool("system_status", "Estado de CPU, memoria, disco y batería", system_status, lectura=True),
    tool("open_app", "Abre un programa instalado", open_app, {"name": S}),
    tool("open_url", "Abre una página web", open_url, {"url": S}),
    tool("web_search", "Abre una búsqueda en el navegador del usuario; no devuelve resultados", web_search,
         {"query": S, "site": _elige("google", "youtube")}, ["query"]),
    tool("media", "Volumen y reproducción", media, {"action": _elige("subir", "bajar", "fijar", "silenciar", "activar", *KEYS), "nivel": {"type": "number", "description": "0 a 100, solo con fijar"}}, ["action"]),
    tool("bateria_auriculares", "Batería real de los auriculares inalámbricos conectados, o por qué no se puede saber", auriculares.texto, lectura=True),
    tool("voz_hablar", "Hace que ULTRON lea en voz alta lo que responde, o que se calle del todo", hablar, {"activo": {"type": "boolean"}}, usuario=True),
    tool("youtube_music", "Maneja YouTube Music en la sección Música de ULTRON. «poner» busca una canción, artista o lista y la reproduce", musica.controlar,
         {"accion": _elige(*musica.ACCIONES), "texto": S}, ["accion"]),
    tool("open_folder", "Abre una carpeta del usuario en el explorador", open_folder, {"name": S}),
    tool("organize_folder", "Ordena por tipo los archivos sueltos de una carpeta; «mis carpetas» son Descargas, Escritorio y Documentos", orden.ordenar,
         {"name": S}, usuario=True, confirmar=lambda name: orden.pregunta(name)),
    tool("modo_turbo", "Activa o quita el modo turbo, que hace lo que pide el usuario sin confirmaciones", modo_turbo, {"activo": {"type": "boolean"}}, usuario=True),
    tool("undo_organize", "Deshace el último orden de carpetas", orden.deshacer, usuario=True),
    tool("tv_control", "Maneja el TV Box de la sala", tv.control, {"accion": _elige("encender", "apagar", "subir", "bajar", "fijar", "reiniciar", *tv.TECLAS),
         "nivel": {"type": "number", "description": "0 a 100, solo con fijar"}}, ["accion"],
         confirmar=lambda accion, nivel=None: "¿Reinicio el TV Box? Se cortará lo que esté puesto." if accion == "reiniciar" else None),
    tool("tv_poner", "Abre una app en el TV Box o, si no es una app, la busca en su YouTube", tv.poner, {"texto": S}),
    tool("tv_buscar", "Busca un video en el YouTube del TV Box", tv.buscar, {"texto": S}),
    tool("tv_video", "Abre un enlace de YouTube en el TV Box", tv.video, {"url": S}),
    tool("instalar_modelos", "Descarga e instala en este PC la voz, Image Studio o la IA local. Son muchos GB", modelos.instalar, {"paquete": _elige("recomendado", *modelos.PAQUETES)}, usuario=True),
    tool("pausar_modelos", "Pausa la instalación de modelos en marcha; lo descargado se conserva", modelos.cancelar, usuario=True),
    tool("carpeta_modelos", "Elige la carpeta donde se instalan los modelos", modelos.poner_carpeta, {"ruta": S}, usuario=True),
    tool("ia_local", "Enciende o apaga la IA de este PC", local.control, {"encender_": {"type": "boolean"}}, usuario=True),
    tool("ia_modelo", "Elige con qué IA local conversa el usuario", local.elegir, {"modelo": _elige("normal", "libre")}, usuario=True),
    tool("modelar_3d", "Crea un modelo 3D en Blender a partir de una descripción; tarda minutos y avisa al terminar", tresd.modelar, {"idea": S},
         confirmar=lambda idea: f"¿Creo un modelo 3D de «{idea[:80]}»? La IA escribirá un programa que se ejecutará en Blender."),
    tool("imagen_editar", "Edita la imagen abierta en Image Studio según lo que pide el usuario: fondo, quitar, cambiar, añadir, ampliar, luz, estilo, variaciones. Trabaja sobre la última versión; tarda minutos y avisa", estudio.editar, {"instruccion": S, "intensidad": {"type": "number", "description": "de 0.1 a 1, solo si el usuario dice cuánto debe cambiar"}}, ["instruccion"], usuario=True),
    tool("imagen_ia", "Elige qué IA local mira las fotos en Image Studio", estudio.poner_ia, {"cual": _elige("normal", "libre")}, usuario=True),
    tool("imagen_modelo", "Elige el modelo de Fooocus con el que edita Image Studio", estudio.poner_modelo, {"nombre": S}, usuario=True),
    tool("imagen_manual", "Edita en Image Studio solo la zona que el usuario pintó a mano", estudio.manual, {"tecnica": S, "mascara": S, "invertir": {"type": "boolean"}, "positivo": S, "negativo": S, "fuerza": {"type": "number"}, "margen": {"type": "integer"}, "cantidad": {"type": "integer"},
         "traducir": {"type": "boolean"}, "lados": {"type": "array", "items": S}, "ajustes": {"type": "object"}}, ["tecnica"], usuario=True),
    tool("imagen_version", "Vuelve a otra versión de la imagen de Image Studio: anterior, original o su número. No borra ninguna", estudio.ir, {"version": S}, usuario=True),
    tool("imagen_guardar", "Guarda en Imágenes la versión actual de Image Studio", estudio.guardar, usuario=True),
    tool("imagen_cancelar", "Cancela la edición de imagen en marcha", estudio.cancelar),
    tool("imagen_abrir", "Abre la carpeta de imágenes editadas", estudio.abrir, usuario=True),
    tool("cancelar_3d", "Cancela el modelo 3D en marcha", tresd.cancelar),
    tool("abrir_3d", "Abre la carpeta de modelos 3D, o uno en Blender", tresd.abrir, {"nombre": S}, [], usuario=True),
    tool("tv_estado", "Qué hay puesto en el TV Box y a qué volumen", tv.estado, lectura=True),
    tool("ventanas", "Minimiza todas las ventanas o las restaura", ventanas, {"accion": _elige("minimizar", "restaurar")}),
    tool("screenshot", "Guarda una captura de pantalla", screenshot),
    tool("analizar_imagen", "Mira una imagen y contesta una pregunta sobre ella. archivo: «adjunta» para la que el usuario puso en el chat, o su nombre en la carpeta de trabajo", vision.analizar, {"archivo": S, "pregunta": S}, lectura=True),
    tool("mirar_pantalla", "Mira lo que hay ahora en la pantalla del usuario", vision.pantalla, {"pregunta": S}, [], usuario=True),
    tool("find_files", "Busca archivos personales por nombre", find_files, {"name": S}, lectura=True),
    tool("weather", "Clima de hoy o de mañana", weather, {"city": S, "dia": _elige("hoy", "mañana")}, [], lectura=True),
    tool("add_note", "Guarda una nota", add_note, {"text": S}),
    tool("list_notes", "Lee las notas", list_notes, lectura=True),
    tool("add_reminder", "Crea un recordatorio dentro de N minutos", add_reminder, {"text": S, "minutes": {"type": "number"}}),
    tool("list_reminders", "Lee los recordatorios pendientes", list_reminders, lectura=True),
    tool("cancel_reminder", "Cancela un recordatorio por su texto", cancel_reminder, {"text": S}),
    tool("lock_pc", "Bloquea la sesión", lock_pc),
    tool("power", "Apaga o reinicia el equipo, o cancela el apagado", power, {"action": _elige("apagar", "reiniciar", "cancelar"), "minutes": {"type": "number"}}, ["action"],
         confirmar=lambda action, minutes=0: None if action == "cancelar" else
         f"¿Confirmas que quieres {action} el equipo{' ' + frases.cuando(minutes) if minutes else ''}? Guarda antes tu trabajo."),
    tool("remember", "Guarda en memoria permanente un dato duradero del usuario. Solo si lo pide o es claramente útil a futuro",
         memoria.recordar, {"texto": S, "tipo": _elige(*memoria.TIPOS)}),
    tool("recall", "Busca en la memoria permanente", recall, {"query": S}, lectura=True),
    tool("correct_memory", "Corrige un recuerdo por su número", memoria.corregir, {"id": {"type": "integer"}, "texto": S}),
    tool("forget", "Elimina un recuerdo por su número", memoria.olvidar, {"id": {"type": "integer"}},
         confirmar=lambda id: f"¿Confirmas que elimine el recuerdo {id}?"),
    tool("procesos", "Programas que más memoria usan", procesos, lectura=True),
    tool("cerrar_programa", "Cierra un programa con normalidad, sin forzar", cerrar_programa, {"nombre": S}, usuario=True,
         confirmar=lambda nombre: f"¿Cierro {nombre}? Guarda antes lo que tengas abierto."),
    tool("listar_archivos", "Lista la carpeta de trabajo", listar_archivos, lectura=True),
    tool("leer_archivo", "Lee un archivo de la carpeta de trabajo", leer_archivo, {"nombre": S}, lectura=True),
    tool("escribir_archivo", "Crea o reemplaza un archivo de texto en la carpeta de trabajo", escribir_archivo, {"nombre": S, "contenido": S}),
    tool("wikipedia", "Consulta Wikipedia en español", wikipedia, {"tema": S}, lectura=True),
    tool("leer_web", "Lee una página cuya dirección dio el usuario o apareció en un resultado", leer_web, {"url": S}, lectura=True),
    tool("contexto", "Qué está usando el usuario, perfil y módulos", contexto_actual, lectura=True),
    tool("estado_modulos", "Estado de los módulos conectados", estado_modulos, lectura=True),
    tool("encender_modulo", "Inicia o detiene un módulo", encender_modulo, {"modulo": _elige("overlay", "league", "cyberhud"), "encender": {"type": "boolean"}}),
    tool("cambiar_perfil", "Cambia el perfil", cambiar_perfil, {"perfil": _elige("normal", "gaming", "trabajo", "concentracion", "descanso")}),
    tool("resumen_sesion", "Resume lo ocurrido en las últimas horas según el registro", resumen_sesion, {"horas": {"type": "number"}}, [], lectura=True),
    tool("pausar_automatizaciones", "Pausa o reanuda todas las automatizaciones", pausar_automatizaciones, {"pausar": {"type": "boolean"}}),
    tool("crear_automatizacion", "Prepara una automatización pausada. disparador hora: valor 08:30; cada: minutos; evento: league.partida_encontrada, "
         "league.fase, overlay.mensajes; proceso_abre o proceso_cierra: nombre.exe; inicio: vacío", crear_automatizacion,
         {"nombre": S, "disparador": _elige("hora", "cada", "evento", "proceso_abre", "proceso_cierra", "inicio"), "valor": S, "perfil": S,
          "acciones": {"type": "array", "items": {"type": "object", "properties": {"herramienta": S, "args": {"type": "object"}}, "required": ["herramienta"]}}},
         ["nombre", "disparador", "acciones"], usuario=True),
    tool("delegar", "Encarga una tarea larga a un agente: investigador, operador, gestor, redactor (código y documentos) o gaming", delegar,
         {"agente": _elige("investigador", "operador", "gestor", "redactor", "gaming"), "encargo": S}, usuario=True),
    tool("crear_objetivo", "Recibe un objetivo complejo, lo divide en tareas con dependencias y las reparte entre los agentes", crear_objetivo,
         {"texto": S, "prioridad": {"type": "integer", "description": "0 baja, 1 normal, 2 alta, 3 urgente"}, "noche": {"type": "boolean"}}, ["texto"], usuario=True),
    tool("estado_objetivos", "Cómo van los objetivos y sus tareas", estado_objetivos, lectura=True),
    tool("control_objetivo", "Pausa, reanuda, cancela o reintenta un objetivo por su número", control_objetivo, {"numero": {"type": "integer"}, "accion": _elige("pausar", "reanudar", "cancelar", "reintentar")}, usuario=True),
    tool("turno_noche", "Empieza o detiene ahora el turno de noche", turno_noche, {"accion": _elige("empezar", "detener")}, usuario=True),
    tool("analizar_ultron", "Analiza el código de ULTRON y sus fallos repetidos, sin cambiar nada", _mejora("texto_analisis"), lectura=True),
    tool("proponer_mejora", "Escribe una propuesta de cambio en un archivo de ULTRON; no la instala", _mejora("proponer"), {"archivo": S, "objetivo": S}, usuario=True),
    tool("probar_mejora", "Prueba una propuesta en una copia de ULTRON", _mejora("probar"), {"numero": {"type": "integer"}}, usuario=True, confirmar=_pregunta_mejora("Pruebo en una copia")),
    tool("aplicar_mejora", "Instala una mejora que pasó las pruebas", _mejora("aplicar"), {"numero": {"type": "integer"}}, usuario=True, confirmar=_pregunta_mejora("Instalo")),
    tool("deshacer_mejora", "Vuelve a la versión anterior a una mejora", _mejora("revertir"), {"numero": {"type": "integer"}}, usuario=True),
    tool("descartar_mejora", "Descarta una propuesta", _mejora("descartar"), {"numero": {"type": "integer"}}, usuario=True),
    tool("diagnostico", "Comprueba si todo ULTRON funciona", diagnostico, lectura=True),
    tool("mi_identidad", "Quién eres: versión, modelo y proveedor que atienden la charla, y modos activos", _propio("mi_identidad"), lectura=True),
    tool("mis_modelos", "Modelos de IA locales instalados, incompletos, cargados o usados, y proveedores", _propio("mis_modelos"), {"buscar": {"type": "boolean", "description": "true vuelve a explorar el disco y los servicios"}}, [], lectura=True),
    tool("mis_capacidades", "Qué puedes hacer ahora, qué está desconectado o sin validar, y tus herramientas", _propio("mis_capacidades"), lectura=True),
    tool("mis_agentes_y_modulos", "Estado de tus agentes y de los módulos League Bridge, Overlay y CyberHUD", _propio("mis_agentes_y_modulos"), lectura=True),
    tool("mi_configuracion", "Tus modos, ajustes y salud del equipo, sin claves", _propio("mi_configuracion"), lectura=True),
    tool("avisar", "Muestra una notificación al usuario", lambda texto: avisos_avisar(texto), {"texto": S}),
]
I, B = {"type": "integer"}, {"type": "boolean"}
DEV = [
    tool("dev_proyecto", "Analiza el proyecto abierto: lenguajes, dependencias, entradas, pruebas, Git, permisos y estructura", dev.resumen, lectura=True, repetible=True),
    tool("dev_listar", "Lista una carpeta del proyecto", dev.listar, {"ruta": S, "profundidad": I}, [], lectura=True),
    tool("dev_leer", "Lee un archivo con números de línea, hasta 400 líneas por vez", dev.leer, {"ruta": S, "desde": I, "hasta": I}, ["ruta"], lectura=True, repetible=True),
    tool("dev_buscar", "Busca un texto o expresión regular en los archivos. archivos: filtro como *.py", dev.buscar, {"texto": S, "archivos": S, "carpeta": S}, ["texto"], lectura=True, repetible=True),
    tool("dev_revisar", "Análisis estático de Python y JSON: errores de sintaxis, nombres sin definir y descuidos", dev.revisar_codigo, lectura=True, repetible=True),
    tool("dev_diferencias", "Cambios hechos desde el punto de partida", dev.diferencias, {"ruta": S}, [], lectura=True, repetible=True),
    tool("dev_escribir", "Crea un archivo o lo reescribe entero", dev.escribir, {"ruta": S, "contenido": S}, confirmar=dev.pregunta_edicion, autorizable=True),
    tool("dev_editar", "Sustituye en un archivo un texto exacto, que debe aparecer una sola vez", dev.editar, {"ruta": S, "buscar": S, "reemplazar": S}, confirmar=dev.pregunta_edicion, autorizable=True),
    tool("dev_carpeta", "Crea una carpeta", dev.carpeta, {"ruta": S}),
    tool("dev_mover", "Mueve o renombra un archivo o carpeta", dev.mover, {"de": S, "a": S}, confirmar=dev.pregunta_edicion, autorizable=True),
    tool("dev_borrar", "Aparta un archivo o carpeta; necesita autorización", dev.borrar, {"ruta": S}, confirmar=dev.pregunta_borrar, autorizable=True),
    tool("dev_ejecutar", "Ejecuta un comando de PowerShell en el proyecto y devuelve su salida. Los programas de desarrollo van directos; lo demás necesita autorización. sin_aislar solo si es imprescindible", dev.ejecutar,
         {"comando": S, "segundos": I, "sin_aislar": B}, ["comando"], confirmar=dev.pregunta_comando, autorizable=True, repetible=True),
    tool("dev_pruebas", "Ejecuta las pruebas del proyecto y las compara con la vez anterior", dev.pruebas, {"segundos": I}, [], repetible=True),
    tool("dev_compilar", "Compila el proyecto", dev.compilar, {"segundos": I}, [], repetible=True),
    tool("dev_instalar", "Instala las dependencias declaradas, o un paquete nuevo con autorización", dev.instalar, {"gestor": _elige("pip", "npm", "cargo"), "paquete": S}, ["gestor"], confirmar=dev.pregunta_instalar, autorizable=True, repetible=True),
    tool("dev_proceso", "Inicia, mira o detiene un proceso largo, como un servidor", dev.proceso, {"accion": _elige("iniciar", "ver", "detener"), "comando": S, "id": I}, ["accion"],
         confirmar=lambda accion, comando="", id=0: dev.pregunta_comando(comando) if accion == "iniciar" else None, autorizable=True, repetible=True),
    tool("dev_git", "Git local. guardar hace un commit con «texto» como mensaje; crear_rama y cambiar_rama usan «texto»; recuperar repone «ruta» desde «version»", dev.git,
         {"accion": _elige("estado", "historial", "diferencias", "ver", "ramas", "iniciar", "crear_rama", "cambiar_rama", "guardar", "recuperar"), "texto": S, "ruta": S, "version": S}, ["accion"], repetible=True),
]
LISTA += DEV + [
    tool("modo_desarrollador", "Activa o desactiva Developer Mode", dev.activar, {"activo": B}, usuario=True),
    tool("abrir_proyecto", "Abre una carpeta en Developer Mode, solo con permiso de lectura", dev.abrir_hablando, {"ruta": S}, usuario=True),
    tool("encargar_desarrollo", "Encarga un trabajo de programación sobre el proyecto abierto en Developer Mode", dev.pedir_hablando, {"texto": S}, usuario=True),
]
CATALOGO = {t["esquema"]["name"]: t for t in LISTA}
