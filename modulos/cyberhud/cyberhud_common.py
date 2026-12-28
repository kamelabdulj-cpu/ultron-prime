"""
cyberhud_common.py - Utilidades compartidas por el asistente, el lanzador y el servidor.
Solo usa la librería estándar de Python.
"""
import base64, json, os, re, shutil, socket, subprocess, sys, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib import error, parse, request

APP_NAME, APP_VERSION = "CyberHUD OS", "2.0.0"
UPDATE_URL = ""   # opcional: una URL que devuelva {"version": "2.1.0", "url": "https://tu-sitio.com/descargas"}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# (etiqueta, plataforma de Riot, región de enrutamiento para account-v1, región para match-v5)
PLATFORMS = [("LAN · Latinoamérica Norte", "la1", "americas", "americas"), ("LAS · Latinoamérica Sur", "la2", "americas", "americas"),
             ("NA · Norteamérica", "na1", "americas", "americas"), ("BR · Brasil", "br1", "americas", "americas"),
             ("EUW · Europa Oeste", "euw1", "europe", "europe"), ("EUNE · Europa Nórdica y Este", "eun1", "europe", "europe"),
             ("TR · Turquía", "tr1", "europe", "europe"), ("RU · Rusia", "ru", "europe", "europe"), ("ME · Medio Oriente", "me1", "europe", "europe"),
             ("KR · Corea", "kr", "asia", "asia"), ("JP · Japón", "jp1", "asia", "asia"),
             ("OCE · Oceanía", "oc1", "asia", "sea"), ("PH · Filipinas", "ph2", "asia", "sea"), ("SG · Singapur", "sg2", "asia", "sea"),
             ("TH · Tailandia", "th2", "asia", "sea"), ("TW · Taiwán", "tw2", "asia", "sea"), ("VN · Vietnam", "vn2", "asia", "sea")]

SECRET_KEYS = ("RIOT_API_KEY", "GEMINI_API_KEY", "GITHUB_TOKEN", "MAP_KEY", "VAULT_PIN", "REMOTE_TOKEN")


# ------------------------------------------------------------------ rutas y configuración
def home_dir():
    env = os.environ.get("CYBERHUD_HOME")
    if env:
        p = Path(env)
    elif os.name == "nt":
        p = Path(os.environ.get("APPDATA") or Path.home()) / "CyberHUD"
    else:
        p = Path.home() / ".cyberhud"
    p.mkdir(parents=True, exist_ok=True)
    return p


def split_config(cfg):
    """Separa la configuración pública de los secretos (claves, PIN, token)."""
    pub, sec = json.loads(json.dumps(cfg)), {}
    for k in SECRET_KEYS:
        v = pub.pop(k, None)
        if v:
            sec[k] = str(v)
    p = pub.get("PTERODACTYL")
    if isinstance(p, dict) and p.get("api_key"):
        sec["PTERODACTYL_API_KEY"] = str(p["api_key"])
        pub["PTERODACTYL"] = {k: v for k, v in p.items() if k != "api_key"}
    return pub, sec


def merge_secrets(cfg, sec):
    for k in SECRET_KEYS:
        if sec.get(k):
            cfg[k] = sec[k]
    if sec.get("PTERODACTYL_API_KEY"):
        cfg.setdefault("PTERODACTYL", {})["api_key"] = sec["PTERODACTYL_API_KEY"]
    return cfg


def dpapi(data, protect=True):
    """Cifrado de Windows (DPAPI): solo este usuario de este PC puede descifrar."""
    if os.name != "nt":
        raise OSError("DPAPI solo existe en Windows")
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    inb, outb = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(outb)):
        raise ctypes.WinError()
    out = ctypes.string_at(outb.pbData, outb.cbData)
    ctypes.windll.kernel32.LocalFree(outb.pbData)
    return out


def save_secrets(home, sec, encrypt=True):
    raw, mode = json.dumps(sec).encode("utf-8"), "PLAIN1"
    if encrypt and os.name == "nt":
        try:
            raw, mode = dpapi(raw, True), "DPAPI1"
        except Exception:
            raw, mode = json.dumps(sec).encode("utf-8"), "PLAIN1"
    (Path(home) / "secrets.dat").write_bytes(mode.encode() + b":" + base64.b64encode(raw))
    return mode


def load_secrets(home):
    f = Path(home) / "secrets.dat"
    if not f.exists():
        return {}
    try:
        mode, _, b = f.read_bytes().partition(b":")
        raw = base64.b64decode(b)
        if mode == b"DPAPI1":
            raw = dpapi(raw, False)
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def load_config(home=None):
    home = Path(home or home_dir())
    cfg = {}
    f = home / "config.json"
    if f.exists():
        try:
            cfg = json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception:
            cfg = {}
    return merge_secrets(cfg, load_secrets(home))


def save_config(home, cfg, encrypt=True):
    home = Path(home)
    pub, sec = split_config(cfg)
    pub["_setup"] = {"done": True, "version": APP_VERSION, "ts": int(time.time())}
    tmp = home / "config.json.tmp"
    tmp.write_text(json.dumps(pub, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, home / "config.json")
    return save_secrets(home, sec, encrypt)


def setup_done(home=None):
    return bool((load_config(home).get("_setup") or {}).get("done"))


def set_prefs(home, prefs):
    """Guarda preferencias de la pared (brillo, escenas por hora, etc.) en extra_state.json."""
    f = Path(home) / "extra_state.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        d = {}
    d.setdefault("prefs", {}).update(prefs)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ sistema
def set_autostart(enabled, command):
    if os.name != "nt":
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, "CyberHUD", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(k, "CyberHUD")
            except FileNotFoundError:
                pass
    return True


def is_autostart():
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "CyberHUD")
            return True
    except OSError:
        return False


def self_command(*args):
    """Comando para volver a lanzar este mismo programa (instalado o desde el código fuente)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("python.exe") and Path(exe[:-10] + "pythonw.exe").exists():
        exe = exe[:-10] + "pythonw.exe"
    return [exe, str(Path(sys.argv[0]).resolve()), *args]


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))   # no envía datos: solo elige la interfaz de red
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def timezone_list():
    try:
        from zoneinfo import available_timezones
        z = sorted(t for t in available_timezones() if "/" in t and not t.startswith(("Etc/", "SystemV/", "US/", "Brazil/", "Canada/", "Chile/", "Mexico/")))
    except Exception:
        z = []
    return z or ["America/Lima", "America/Bogota", "America/Mexico_City", "America/Santiago", "America/Argentina/Buenos_Aires", "America/New_York", "Europe/Madrid", "UTC"]


def detect_timezone():
    try:
        import tzlocal
        z = tzlocal.get_localzone_name() or "UTC"
        return "UTC" if z.startswith("Etc/") else z
    except Exception:
        return "UTC"


def find_adb(extra_dirs=()):
    for d in extra_dirs:
        for n in ("adb.exe", "adb"):
            p = Path(d) / n
            if p.exists():
                return str(p)
    return shutil.which("adb") or ""


def qr_matrix(text):
    try:
        import segno
        return [[bool(c) for c in row] for row in segno.make(text, error="m").matrix]
    except Exception:
        return []


def make_diagnostics(home, dest=None):
    """ZIP para soporte técnico: registros y configuración SIN claves."""
    home = Path(home)
    dest = Path(dest or (Path.home() / "Desktop" if (Path.home() / "Desktop").exists() else home))
    out = dest / f"CyberHUD-diagnostico-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    pub, _ = split_config(load_config(home))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("config_sin_claves.json", json.dumps(pub, indent=2, ensure_ascii=False))
        z.writestr("sistema.txt", f"{APP_NAME} {APP_VERSION}\nPython {sys.version}\nPlataforma {sys.platform}\nIP local {local_ip()}\n")
        for f in sorted((home / "logs").glob("*.log"))[-3:] if (home / "logs").exists() else []:
            z.write(f, f"logs/{f.name}")
    return out


# ------------------------------------------------------------------ pruebas de conexión (para el asistente)
def _http(url, headers=None, data=None, timeout=8):
    h = {"User-Agent": "Mozilla/5.0", **(headers or {})}
    if data is not None:
        data = json.dumps(data).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    with request.urlopen(request.Request(url, data=data, headers=h), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore") or "{}")


def _riot_msg(e):
    return {401: "Riot rechazó la key. Regénerala en developer.riotgames.com", 403: "Key vencida o mal copiada (las de desarrollo duran 24 h)",
            404: "No se encontró ese Riot ID. Revisa nombre, tag y servidor", 429: "Demasiadas consultas: espera un momento"}.get(e.code, f"Riot respondió HTTP {e.code}")


def test_riot(key, riot_id, platform):
    try:
        if "#" not in riot_id:
            return False, "El Riot ID debe llevar #  (ej. Nombre#TAG)"
        _, _, region, _ = next(p for p in PLATFORMS if p[1] == platform)
        name, tag = riot_id.split("#", 1)
        h = {"X-Riot-Token": key}
        acc = _http(f"https://{region}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/{parse.quote(name)}/{parse.quote(tag)}", h)
        ents = _http(f"https://{platform}.api.riotgames.com/lol/league/v4/entries/by-puuid/{acc['puuid']}", h)
        e = next((x for x in (ents if isinstance(ents, list) else []) if x.get("queueType") == "RANKED_SOLO_5x5"), None)
        return True, f"Conectado · {e['tier']} {e.get('rank', '')} {e['leaguePoints']} LP" if e else "Conectado · sin rango en solo/duo"
    except error.HTTPError as e:
        return False, _riot_msg(e)
    except Exception as e:
        return False, f"Sin conexión con Riot ({e})"


def test_gemini(key):
    """Valida la key y devuelve los modelos Flash disponibles (más nuevo primero)."""
    try:
        j = _http("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", {"x-goog-api-key": key})
        names = [m["name"].split("/")[-1] for m in j.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
        flash = [n for n in names if "flash" in n and not re.search(r"image|tts|live|audio|embed|thinking|exp|preview|8b|lite", n)]

        def ver(n):
            m = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
            return float(m.group(1)) if m else 0.0
        flash = sorted(set(flash), key=lambda n: (-ver(n), n))
        return True, f"Key válida · {len(flash)} modelos Flash disponibles", flash
    except error.HTTPError as e:
        return False, ("Gemini rechazó la key" if e.code in (400, 401, 403) else f"Gemini respondió HTTP {e.code}"), []
    except Exception as e:
        return False, f"Sin conexión con Gemini ({e})", []


def test_adb(adb, target):
    if not adb:
        return False, "No se encontró adb.exe (el instalador lo incluye)"
    try:
        r = subprocess.run([adb, "connect", target], capture_output=True, text=True, timeout=12,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (r.stdout + r.stderr).strip()
        return ("connected" in out and "cannot" not in out and "failed" not in out), out[:140] or "sin respuesta"
    except Exception as e:
        return False, str(e)[:140]


def adb_pair(adb, target, code):
    try:
        r = subprocess.run([adb, "pair", target, code], capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (r.stdout + r.stderr).strip()
        return "Successfully paired" in out, out[:140]
    except Exception as e:
        return False, str(e)[:140]


def scan_port(port=5555, timeout=0.4, workers=96):
    base = local_ip().rsplit(".", 1)[0]
    found = []

    def chk(h):
        try:
            with socket.create_connection((h, port), timeout):
                found.append(h)
        except OSError:
            pass
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(chk, [f"{base}.{i}" for i in range(1, 255)]))
    return sorted(found, key=lambda x: int(x.rsplit(".", 1)[1]))


def test_minecraft(host, port):
    import struct

    def vi(n):
        o = b""
        while True:
            b = n & 0x7F
            n >>= 7
            o += bytes([b | (0x80 if n else 0)])
            if not n:
                return o

    def rvi(s):
        n = sh = 0
        while True:
            b = s.recv(1)
            if not b:
                raise ConnectionError("cerrada")
            n |= (b[0] & 0x7F) << sh
            sh += 7
            if not b[0] & 0x80:
                return n
    try:
        with socket.create_connection((host, int(port)), 4) as s:
            s.settimeout(4)
            h = host.encode()
            pkt = b"\x00" + vi(765) + vi(len(h)) + h + struct.pack(">H", int(port)) + vi(1)
            s.sendall(vi(len(pkt)) + pkt + b"\x01\x00")
            rvi(s), rvi(s)
            n, data = rvi(s), b""
            while len(data) < n:
                c = s.recv(n - len(data))
                if not c:
                    break
                data += c
        j = json.loads(data.decode("utf-8", "ignore"))
        return True, f"En línea · {j.get('players', {}).get('online', 0)}/{j.get('players', {}).get('max', 0)} jugadores · {j.get('version', {}).get('name', '')}"
    except Exception as e:
        return False, f"No responde ({type(e).__name__})"


def test_ptero(url, server_id, key):
    try:
        j = _http(f"{url.rstrip('/')}/api/client/servers/{server_id}/resources", {"Authorization": "Bearer " + key, "Accept": "application/vnd.pterodactyl.v1+json"})
        return True, f"Pterodactyl: {j['attributes'].get('current_state', '?')}"
    except error.HTTPError as e:
        return False, "Key sin permiso o servidor no encontrado" if e.code in (401, 403, 404) else f"HTTP {e.code}"
    except Exception as e:
        return False, f"Sin conexión ({type(e).__name__})"


def geocode(query):
    """Busca coordenadas por nombre de ciudad (Open-Meteo; para uso comercial usa un proveedor con licencia)."""
    try:
        j = _http("https://geocoding-api.open-meteo.com/v1/search?count=6&language=es&name=" + parse.quote(query))
        return [{"label": f"{r['name']}, {r.get('admin1', '')}, {r.get('country', '')}".replace(", ,", ","), "lat": r["latitude"], "lon": r["longitude"],
                 "tz": r.get("timezone", "")} for r in j.get("results", [])]
    except Exception:
        return []


def check_update():
    if not UPDATE_URL:
        return None
    try:
        j = _http(UPDATE_URL, timeout=6)
        newer = tuple(int(x) for x in str(j["version"]).split(".")) > tuple(int(x) for x in APP_VERSION.split("."))
        return j if newer else None
    except Exception:
        return None
