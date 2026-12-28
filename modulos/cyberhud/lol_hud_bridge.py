#!/usr/bin/env python3
"""
lol_hud_bridge.py - Cyberpunk Ambient HUD para proyector Android (HY300)

Solo LEE la Live Client Data API oficial de Riot (127.0.0.1:2999).
No toca el proceso del juego. Solo librería estándar (sin pip install).

Uso:
  python lol_hud_bridge.py              # modo normal (LoL real / Practice Tool)
  python lol_hud_bridge.py --demo       # simula partidas sin abrir LoL
  python lol_hud_bridge.py --dump       # imprime 1 lectura de la API y sale
  python lol_hud_bridge.py --no-adb     # no envía comandos ADB
"""
import argparse, asyncio, json, os, re, shutil, socket, sys, ssl, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error, parse, request

RES = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)       # recursos incluidos (html, adb)
BASE = Path(os.environ.get("CYBERHUD_HOME") or Path(__file__).resolve().parent)   # datos del usuario (config, historial)

# ---------------- CONFIG (puedes sobrescribir con config.json) ----------------
CFG = {
    "PROJECTOR": "192.168.1.50:5555",
    "PORT": 8777,
    "RIOT_API_KEY": os.getenv("RIOT_API_KEY", ""),   # developer.riotgames.com
    "RIOT_ID": "TuNombre#TAG",                       # Riot ID completo
    "PLATFORM": "la1",       # la1 = LAN (Perú), la2 = LAS. Verifica tu servidor.
    "REGION": "americas",
    "QUEUE": "RANKED_SOLO_5x5",
    "POLL_SECS": 3,
    "RANK_REFRESH_SECS": 180,
    "END_MISSES": 2,         # fallos seguidos para considerar fin de partida
    "ROTATE_SECS": 15,       # rotación duelo <-> tabla en la Grieta
    "HOTKEYS": {"next": "F9", "auto": "F10", "pomo": "F8"},  # F9 vista/escena, F10 pausa rotación, F8 pomodoro
    "IDLE_SCENES": ["hud", "words", "music", "focus", "art", "cinema", "city", "ia", "dev"],
    "SCENE_SECS": 0,         # >0 rota las escenas de reposo solas cada N s
    "LAT": -12.05, "LON": -77.04,   # clima (Open-Meteo, sin key). Ajusta a tu zona
    "POMO_WORK": 25, "POMO_BREAK": 5, "ART_SECS": 30,
}
if (BASE / "config.json").exists():
    CFG.update(json.loads((BASE / "config.json").read_text(encoding="utf-8-sig")))  # tolera BOM del Bloc de notas

# --- secretos (claves cifradas) y zona horaria elegida en el asistente ---
try:
    from cyberhud_common import load_secrets, merge_secrets
    merge_secrets(CFG, load_secrets(BASE))
except Exception as _e:
    print("secretos:", _e)
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None
_TZ = None
if CFG.get("TIMEZONE") and ZoneInfo:
    try:
        _TZ = ZoneInfo(str(CFG["TIMEZONE"]))
    except Exception:
        print("TIMEZONE no válida:", CFG.get("TIMEZONE"))


def tz_dt(ts=None):
    """Fecha y hora en la zona horaria elegida (o la del sistema si no hay)."""
    ts = time.time() if ts is None else ts
    return datetime.fromtimestamp(ts, _TZ) if _TZ else datetime.fromtimestamp(ts).astimezone()


LIVE_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
ACC_FILE = BASE / "last_account.json"   # última cuenta con la que se jugó
if ACC_FILE.exists():
    try:
        CFG["RIOT_ID"] = json.loads(ACC_FILE.read_text(encoding="utf-8"))["RIOT_ID"]
    except Exception:
        pass


def hist_file():
    """Historial de LP separado por cuenta, para que los promedios no se mezclen."""
    safe = "".join(c if c.isalnum() else "_" for c in CFG["RIOT_ID"])
    return BASE / f"lp_history_{safe}.json"

# La API local usa un certificado de Riot autofirmado: se desactiva la
# verificación SOLO para 127.0.0.1.
LOCAL_CTX = ssl.create_default_context()
LOCAL_CTX.check_hostname = False
LOCAL_CTX.verify_mode = ssl.CERT_NONE

STATE = {"mode": "idle", "game": None, "rank": None, "lp_stats": None,
         "demo": False, "server_time": 0, "tz_offset": 0, "activity": None,
         "view": {"cur": "duel", "auto": True}, "players_info": {}, "summary": None,
         "scene": CFG.get("IDLE_SCENES", ["hud"])[0], "scenes": CFG.get("IDLE_SCENES", ["hud"]),
         "focus": None, "tasks": [], "art": {"files": [], "idx": 0}, "weather": None, "history": []}
LOCK = threading.Lock()


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# ---------------------------- ADB (no bloqueante) ----------------------------
ADB_ON = True


def adb_bin():
    """Ruta de adb: ADB_PATH del config > PATH > adb.exe junto al script > 'adb'."""
    if CFG.get("ADB_PATH"):
        return CFG["ADB_PATH"]
    found = shutil.which("adb")
    if found:
        return found
    for d in (RES, RES / "platform-tools", BASE):
        for name in ("adb.exe", "adb"):
            if (d / name).exists():
                return str(d / name)
    return "adb"


def _adb(args):
    try:
        r = subprocess.run([adb_bin(), "-s", CFG["PROJECTOR"], *args],
                           capture_output=True, text=True, timeout=12)
        out = (r.stdout + r.stderr).strip()
        if out:
            log("adb:", out[:160])
    except Exception as e:
        log("adb error:", e)


def adb(*args):
    if ADB_ON:
        threading.Thread(target=_adb, args=(list(args),), daemon=True).start()


def adb_connect():
    if not ADB_ON:
        return
    try:
        r = subprocess.run([adb_bin(), "connect", CFG["PROJECTOR"]],
                           capture_output=True, text=True, timeout=12)
        log("adb connect:", (r.stdout + r.stderr).strip())
    except Exception as e:
        log("No se pudo ejecutar ADB. Revisa la dirección del proyector en Configuración ->", e)


def open_hud(url):
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url)


# ------------------------------ Live Client API ------------------------------
def get_json(url, headers=None, ctx=None, timeout=2.5):
    req = request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with request.urlopen(req, timeout=timeout, context=ctx) as r:
        return json.loads(r.read().decode("utf-8"))


def poll_live():
    """Devuelve el dict de allgamedata o None si no hay partida."""
    try:
        return get_json(LIVE_URL, ctx=LOCAL_CTX)
    except (error.URLError, ConnectionError, TimeoutError, socket.timeout,
            ssl.SSLError, json.JSONDecodeError, OSError):
        return None


def pname(p):
    return p.get("riotIdGameName") or p.get("summonerName", "")


def prid(p):
    rid = p.get("riotId") or ""
    if "#" not in rid and p.get("riotIdGameName") and p.get("riotIdTagLine"):
        rid = f'{p["riotIdGameName"]}#{p["riotIdTagLine"]}'
    return rid


def pview(p):
    s = p.get("scores", {})
    raw = (p.get("rawChampionName") or "").split("_")[-1] or p.get("championName", "")
    return {"rid": prid(p), "name": pname(p), "champ": raw, "champName": p.get("championName", ""),
            "level": p.get("level", 1), "k": s.get("kills", 0), "d": s.get("deaths", 0),
            "a": s.get("assists", 0), "cs": s.get("creepScore", 0),
            "team": p.get("team", ""), "position": p.get("position", ""),
            "items": [i.get("itemID") for i in p.get("items", [])]}


ORDER_POS = {"TOP": 0, "JUNGLE": 1, "MIDDLE": 2, "BOTTOM": 3, "UTILITY": 4}
MULTI = {2: "DOBLE KILL", 3: "TRIPLE KILL", 4: "CUÁDRUPLE KILL", 5: "PENTAKILL"}
DRAGON = {"Water": "de Agua", "Fire": "Infernal", "Earth": "de Montaña", "Air": "de Nube",
          "Hextech": "Hextech", "Chemtech": "Quimtech", "Elder": "Anciano"}
OBJ = {"BaronKill": "Barón", "HeraldKill": "Heraldo", "HordeKill": "Larvas del Vacío", "AtakhanKill": "Atakhan"}


def make_teams(players, me):
    key = lambda p: ORDER_POS.get(p.get("position", ""), 9)
    ally = sorted([p for p in players if p.get("team") == me.get("team")], key=key)
    foe = sorted([p for p in players if p.get("team") != me.get("team")], key=key)
    mk = lambda p: {**pview(p), "me": p is me}
    return {"ally": [mk(p) for p in ally], "enemy": [mk(p) for p in foe]}


def make_feed(d, players, me):
    """Eventos relevantes (objetivos, multikills, torres y tus kills/muertes)."""
    team_of = {pname(p): p.get("team") for p in players}
    champ_of = {pname(p): p.get("championName", "") for p in players}
    mine, myteam = pname(me), me.get("team")
    out = []
    for e in d.get("events", {}).get("Events", []):
        n, k, txt, kt = e.get("EventName"), e.get("KillerName", ""), None, None
        kt = team_of.get(k)
        if n == "ChampionKill":
            v = e.get("VictimName", "")
            if mine in (k, v) or mine in e.get("Assisters", []):
                txt = f"{champ_of.get(k, 'Torre')} eliminó a {champ_of.get(v, v)}"
        elif n == "Multikill":
            txt = f"{champ_of.get(k, k)}: {MULTI.get(e.get('KillStreak'), 'MULTIKILL')}"
        elif n == "FirstBlood":
            txt = "Primera sangre"
        elif n == "Ace":
            kt = e.get("AcingTeam")
            txt = "ACE"
        elif n == "DragonKill":
            txt = f"Dragón {DRAGON.get(e.get('DragonType'), '')}".strip()
        elif n in OBJ:
            txt = OBJ[n]
        elif n in ("TurretKilled", "InhibKilled"):
            m = re.search(r"_T(\d)_", e.get(n, ""))
            if m:
                lost = "ORDER" if m.group(1) == "1" else "CHAOS"
                kt = "CHAOS" if lost == "ORDER" else "ORDER"
                txt = ("Torre " if n == "TurretKilled" else "Inhibidor ") + ("aliada" if lost == myteam else "rival") + " destruida"
        if not txt:
            continue
        side = "neutral" if not kt else ("ally" if kt == myteam else "enemy")
        if n in OBJ or n == "DragonKill":
            txt += " asegurado por " + {"ally": "tu equipo", "enemy": "el rival", "neutral": "?"}[side]
        t = int(e.get("EventTime", 0))
        out.append({"t": f"{t // 60}:{t % 60:02d}", "txt": txt, "side": side})
    return out[-6:]


def game_result(d):
    for e in d.get("events", {}).get("Events", []):
        if e.get("EventName") == "GameEnd":
            return e.get("Result")
    return None


def parse_game(d):
    ap = d.get("activePlayer", {})
    me_name = ap.get("riotIdGameName") or ap.get("summonerName", "")
    players = d.get("allPlayers", [])
    me = next((p for p in players if pname(p) == me_name), None) or \
        next((p for p in players if p.get("summonerName", "") == ap.get("summonerName", "?")), None)
    if not me:
        return None
    enemies = [p for p in players if p.get("team") != me.get("team")]
    lane = next((p for p in enemies if p.get("position") and p.get("position") == me.get("position")), None)
    lane = lane or (enemies[0] if enemies else None)
    return {"riot_id": ap.get("riotId", ""),
            "time": int(d.get("gameData", {}).get("gameTime", 0)),
            "map": d.get("gameData", {}).get("mapName", ""),
            "mode": d.get("gameData", {}).get("gameMode", ""),
            "me": pview(me), "lane": pview(lane) if lane else None,
            "enemies": [pview(p) for p in enemies if p is not lane],
            "aram": d.get("gameData", {}).get("gameMode", "") in ("ARAM", "KIWI"),
            "teams": make_teams(players, me), "feed": make_feed(d, players, me),
            "result": game_result(d)}


# --------------------------- Rango / LP (API de Riot) ---------------------------
_puuid = {}


def fetch_rank():
    key = CFG["RIOT_API_KEY"]
    if not key or "#" not in CFG["RIOT_ID"] or CFG["RIOT_ID"].startswith("TuNombre"):
        set_rank_err("Falta tu Riot ID o tu Riot API Key: abre «Configuración» desde el icono de CyberHUD (bandeja)")
        return None
    h = {"X-Riot-Token": key}
    try:
        if "v" not in _puuid:
            name, tag = CFG["RIOT_ID"].split("#", 1)
            u = (f"https://{CFG['REGION']}.api.riotgames.com/riot/account/v1/accounts/"
                 f"by-riot-id/{parse.quote(name)}/{parse.quote(tag)}")
            _puuid["v"] = get_json(u, h, timeout=8)["puuid"]
        u = (f"https://{CFG['PLATFORM']}.api.riotgames.com/lol/league/v4/entries/"
             f"by-puuid/{_puuid['v']}")
        entries = get_json(u, h, timeout=8)
    except error.HTTPError as e:
        log(f"Riot API HTTP {e.code} en {parse.urlparse(e.url).netloc}{parse.urlparse(e.url).path[:42]}... (403 = key vencida/rechazada)")
        set_rank_err({401: "Riot rechazó la key: regénerala en developer.riotgames.com", 403: "Riot rechazó la key (vencida o mal copiada): regénerala en developer.riotgames.com",
                      404: "Riot no encuentra ese Riot ID: revisa RIOT_ID y PLATFORM", 429: "Riot: demasiadas consultas, reintenta en un momento"}.get(e.code, f"Riot respondió HTTP {e.code}"))
        return None
    except Exception as e:
        log("Riot API error:", e)
        set_rank_err("Sin conexión con Riot")
        return None
    e = next((x for x in entries if x.get("queueType") == CFG["QUEUE"]), None)
    if not e:
        return {"tier": "UNRANKED", "rank": "", "lp": 0, "wins": 0, "losses": 0}
    return {"tier": e["tier"], "rank": e.get("rank", ""), "lp": e["leaguePoints"],
            "wins": e["wins"], "losses": e["losses"]}


TIER_ORD = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND"]
DIV_ORD = {"IV": 0, "III": 1, "II": 2, "I": 3}


def lp_score(h):
    if h["t"] in TIER_ORD:
        return TIER_ORD.index(h["t"]) * 400 + DIV_ORD.get(h["d"], 0) * 100 + h["lp"]
    return 7 * 400 + h["lp"]  # Master+ no tiene divisiones


def lp_history_update(r):
    try:
        hist = json.loads(hist_file().read_text(encoding="utf-8"))
    except Exception:
        hist = []
    snap = {"t": r["tier"], "d": r["rank"], "lp": r["lp"], "w": r["wins"], "l": r["losses"]}
    if not hist or {k: hist[-1].get(k) for k in snap} != snap:
        hist.append({**snap, "ts": int(time.time())})
        hist_file().write_text(json.dumps(hist[-300:]), encoding="utf-8")
    wins, losses = [], []
    for a, b in zip(hist, hist[1:]):
        if (a["t"], a["d"]) != (b["t"], b["d"]):
            continue  # cambio de división: el delta no es comparable
        if b["w"] == a["w"] + 1 and b["l"] == a["l"]:
            wins.append(b["lp"] - a["lp"])
        elif b["l"] == a["l"] + 1 and b["w"] == a["w"]:
            losses.append(b["lp"] - a["lp"])
    avg = lambda x: round(sum(x) / len(x), 1) if x else None
    trend = []
    for a, b in zip([None] + hist, hist):
        res = None
        if a and (a["t"], a["d"]) == (b["t"], b["d"]) or a and b["w"] + b["l"] == a["w"] + a["l"] + 1:
            res = "W" if b["w"] == a["w"] + 1 else "L" if b["l"] == a["l"] + 1 else None
        trend.append({"v": lp_score(b), "r": res, "lp": b["lp"]})
    return {"avg_win": avg(wins), "avg_loss": avg(losses),
            "n_win": len(wins), "n_loss": len(losses), "trend": trend[-15:]}


def refresh_rank(quiet=False):
    r = fetch_rank()
    if r:
        st = lp_history_update(r)
        with LOCK:
            STATE["rank"], STATE["lp_stats"] = r, st
            STATE["rank_err"] = None
        if not quiet:
            log(f"Rango: {r['tier']} {r['rank']} {r['lp']} LP | LP stats: {st}")


def use_account(rid):
    """Cambia a la cuenta que está jugando (detectada desde la partida)."""
    if not rid or "#" not in rid or rid.lower() == CFG["RIOT_ID"].lower():
        return
    CFG["RIOT_ID"] = rid
    _puuid.clear()
    with LOCK:
        STATE["rank"] = STATE["lp_stats"] = None
    ACC_FILE.write_text(json.dumps({"RIOT_ID": rid}), encoding="utf-8")
    log("Cuenta detectada:", rid)
    threading.Thread(target=refresh_rank, daemon=True).start()


# ------------------------- Stats del sistema (widgets) -------------------------
# CPU/RAM: psutil (pip install psutil). GPU: nvidia-smi (viene con el driver NVIDIA).
# Temp. de CPU en Windows: opcional, requiere LibreHardwareMonitor con su servidor
# web activado (Options > Remote Web Server > Run, puerto 8085).
LHM_URL = CFG.get("LHM_URL", "http://127.0.0.1:8085/data.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
try:
    import psutil
except ImportError:
    psutil = None


def gpu_stats():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3,
            creationflags=NOWIN).stdout.strip().splitlines()[0]
        u, t, mu, mt = [float(x) for x in out.split(",")]
        return {"util": u, "temp": t, "vram_used": mu / 1024, "vram_total": mt / 1024}
    except Exception:
        return None


def _find_temp(node):
    if str(node.get("Text", "")) in ("CPU Package", "Core (Tctl/Tdie)", "CPU (Tctl/Tdie)", "Core Average") \
            and "°C" in str(node.get("Value", "")):
        return float(str(node["Value"]).split()[0].replace(",", "."))
    for ch in node.get("Children", []):
        v = _find_temp(ch)
        if v is not None:
            return v
    return None


def cpu_temp():
    try:
        return _find_temp(get_json(LHM_URL, timeout=0.8))
    except Exception:
        return None


def sys_loop(demo=False):
    if psutil:
        psutil.cpu_percent(None)
    n = 0
    while True:
        n += 1
        if demo:
            s = {"cpu": 18 + n % 30, "ram": 54.0, "cpu_temp": 61, "ram_used": 12.9, "ram_total": 24.0,
                 "gpu": {"util": 9 + n % 20, "temp": 48, "vram_used": 1.8, "vram_total": 8.0}}
        else:
            s = {"cpu": None, "ram": None, "ram_used": None, "ram_total": None,
                 "cpu_temp": cpu_temp(), "gpu": gpu_stats()}
            if psutil:
                vm = psutil.virtual_memory()
                s.update(cpu=psutil.cpu_percent(None), ram=vm.percent,
                         ram_used=vm.used / 2**30, ram_total=vm.total / 2**30)
        if demo:
            s["net"] = {"down": 40 + n % 30 * 1.7, "up": 4 + n % 7 * 0.6}
        elif psutil:
            io, now = psutil.net_io_counters(), time.time()
            if NETPREV["io"]:
                dt = max(now - NETPREV["t"], 0.1)
                s["net"] = {"down": (io.bytes_recv - NETPREV["io"].bytes_recv) * 8 / 1e6 / dt,
                            "up": (io.bytes_sent - NETPREV["io"].bytes_sent) * 8 / 1e6 / dt}
            NETPREV["io"], NETPREV["t"] = io, now
        with LOCK:
            STATE["sys"] = s
        time.sleep(2)


# ------------------- Jugadores (Riot API), vistas, hotkeys y resumen -------------------
INFO_CACHE, LAST, PRE, _champ = {}, {}, {"rank": None, "match": None}, {}


def riot_get(url):
    """GET a la API de Riot con la key; reintenta 1 vez si hay 429. None si falla."""
    if not CFG["RIOT_API_KEY"]:
        return None
    for _ in range(2):
        try:
            return get_json(url, {"X-Riot-Token": CFG["RIOT_API_KEY"]}, timeout=8)
        except error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", "2")) + 0.5)
                continue
            if e.code != 404:
                warn_once(f"riot{e.code}", f"Riot API HTTP {e.code} en {parse.urlparse(url).path[:50]}")
            return None
        except Exception as e:
            warn_once("riotx", f"Riot API error: {e}")
            return None
    return None


def ensure_puuid():
    if "v" not in _puuid and "#" in CFG["RIOT_ID"]:
        name, tag = CFG["RIOT_ID"].split("#", 1)
        j = riot_get(f"https://{CFG['REGION']}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/"
                     f"{parse.quote(name)}/{parse.quote(tag)}")
        if j:
            _puuid["v"] = j["puuid"]
    return _puuid.get("v")


def champ_names():
    if not _champ:
        try:
            v = get_json("https://ddragon.leagueoflegends.com/api/versions.json", timeout=8)[0]
            d = get_json(f"https://ddragon.leagueoflegends.com/cdn/{v}/data/en_US/champion.json", timeout=15)["data"]
            _champ.update({int(c["key"]): {"champ": c["id"], "name": c["name"]} for c in d.values()})
        except Exception as e:
            warn_once("ddragon", f"No pude leer campeones de Data Dragon: {e}")
    return _champ


def player_info(p):
    rid, key = p["rid"], p["rid"].lower()
    if "#" not in rid or key in INFO_CACHE:
        return  # bots o ya consultado
    INFO_CACHE[key] = True
    name, tag = rid.split("#", 1)
    R, P = CFG["REGION"], CFG["PLATFORM"]
    a = riot_get(f"https://{R}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/"
                 f"{parse.quote(name)}/{parse.quote(tag)}")
    if not a:
        return
    puuid = a["puuid"]
    ents = riot_get(f"https://{P}.api.riotgames.com/lol/league/v4/entries/by-puuid/{puuid}") or []
    e = next((x for x in ents if x.get("queueType") == CFG["QUEUE"]), None)
    top = riot_get(f"https://{P}.api.riotgames.com/lol/champion-mastery/v4/champion-masteries/"
                   f"by-puuid/{puuid}/top?count=3") or []
    names = champ_names()
    info = {"top": [{**names.get(m["championId"], {"champ": "", "name": "?"}),
                     "pts": m.get("championPoints", 0)} for m in top]}
    if e:
        g = e["wins"] + e["losses"]
        info.update(tier=e["tier"], div=e.get("rank", ""), lp=e["leaguePoints"],
                    wr=round(e["wins"] * 100 / g) if g else 0, games=g)
    else:
        info["tier"] = "UNRANKED"
    with LOCK:
        STATE["players_info"][rid.lower()] = info


def _pi(p):
    try:
        player_info(p)
    except Exception as e:
        warn_once("pi", f"info de jugador falló: {e}")


# --- vistas: duelo <-> tabla ---
VIEW = {"cur": "duel", "auto": True, "since": time.time()}


def publish_view():
    with LOCK:
        STATE["view"] = {"cur": VIEW["cur"], "auto": VIEW["auto"]}


def reset_view(aram):
    VIEW.update(cur="table" if aram else "duel", since=time.time())
    publish_view()


def next_view():
    VIEW.update(cur="table" if VIEW["cur"] == "duel" else "duel", since=time.time())
    publish_view()
    log("Vista:", VIEW["cur"])


def toggle_auto():
    VIEW.update(auto=not VIEW["auto"], since=time.time())
    publish_view()
    log("Rotación automática:", "ON" if VIEW["auto"] else "OFF")


def view_loop():
    while True:
        time.sleep(0.5)
        with LOCK:
            g = STATE["game"]
        if not g:
            continue
        if g.get("aram"):
            if VIEW["cur"] != "table":
                reset_view(True)  # ARAM: sin duelo, siempre tabla
        elif VIEW["auto"] and time.time() - VIEW["since"] >= CFG["ROTATE_SECS"]:
            next_view()


def hotkey_loop():
    """Hotkeys globales con RegisterHotKey (no engancha el teclado)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hk = [CFG["HOTKEYS"].get(k, d) for k, d in (("next", "F9"), ("auto", "F10"), ("pomo", "F8"))]
        for i, name in enumerate(hk, 1):
            if not u.RegisterHotKey(None, i, 0x4000, 0x6F + int(name.upper().lstrip("F"))):
                log(f"No pude registrar {name} (¿otra app la usa?)")
        msg = wintypes.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                {1: hk_next, 2: toggle_auto, 3: pomo_toggle}[msg.wParam]()
    except Exception as e:
        log("hotkeys desactivadas:", e)


# --- inicio / fin de partida y resumen ---
def publish_summary(s):
    with LOCK:
        STATE["summary"] = dict(s)


def clear_summary(sid):
    with LOCK:
        if STATE["summary"] and STATE["summary"].get("id") == sid:
            STATE["summary"] = None


def game_started(game):
    with LOCK:
        STATE["summary"] = None
        if not STATE["demo"]:
            STATE["players_info"] = {}
    INFO_CACHE.clear()
    reset_view(game["aram"])
    threading.Thread(target=_pregame, args=(game,), daemon=True).start()
    COACH["calls"] = 0
    coach_matchup(game)


def _pregame(game):
    with LOCK:
        PRE["rank"] = dict(STATE["rank"]) if STATE["rank"] else None
    if STATE["demo"]:
        return
    puuid = ensure_puuid()
    if puuid:
        ids = riot_get(f"https://{CFG.get('MATCH_REGION', CFG['REGION'])}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids?count=1")
        PRE["match"] = ids[0] if ids else None
    ps = game["teams"]["ally"] + game["teams"]["enemy"]
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(_pi, ps))


def game_ended():
    last = LAST.get("g")
    if not last:
        return
    me = last["me"]
    s = {"id": time.time(), "champ": me["champ"], "champName": me["champName"], "k": me["k"], "d": me["d"],
         "a": me["a"], "cs": me["cs"], "dur": last["time"], "mode": last["mode"], "result": last.get("result"),
         "damage": None, "lp_delta": None, "promo": None, "ready": False}
    publish_summary(s)
    t = threading.Timer(45, clear_summary, args=[s["id"]])
    t.daemon = True
    t.start()
    threading.Thread(target=_summary_data, args=(s,), daemon=True).start()


def _summary_data(s):
    def upd(**kw):
        s.update(kw)
        with LOCK:
            cur = STATE["summary"]
        if cur and cur.get("id") == s["id"]:
            publish_summary(s)

    if STATE["demo"]:
        time.sleep(3)
        upd(result="Win", damage=24518, lp_delta=21, ready=True)
        coach_review(s)
        return
    puuid, before, R = ensure_puuid(), PRE.get("rank"), CFG.get("MATCH_REGION", CFG["REGION"])
    if not puuid:
        upd(ready=True)
        coach_review(s)
        return
    rank_done, match_done = before is None, False
    for _ in range(12):  # hasta ~72 s: el LP sale antes que Match-V5
        time.sleep(6)
        if not rank_done:
            refresh_rank(quiet=True)
            a = STATE["rank"]
            if a and a["wins"] + a["losses"] > before["wins"] + before["losses"]:
                won = a["wins"] > before["wins"]
                if (a["tier"], a["rank"]) == (before["tier"], before["rank"]):
                    upd(result="Win" if won else "Lose", lp_delta=a["lp"] - before["lp"])
                else:
                    upd(result="Win" if won else "Lose", promo="SUBES DE DIVISIÓN" if won else "BAJAS DE DIVISIÓN")
                rank_done = True
        if not match_done:
            ids = riot_get(f"https://{R}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids?count=1")
            if ids and ids[0] != PRE.get("match"):
                info = (riot_get(f"https://{R}.api.riotgames.com/lol/match/v5/matches/{ids[0]}") or {}).get("info", {})
                me = next((p for p in info.get("participants", []) if p.get("puuid") == puuid), None)
                if me:
                    upd(result="Win" if me["win"] else "Lose", damage=me["totalDamageDealtToChampions"],
                        k=me["kills"], d=me["deaths"], a=me["assists"],
                        cs=me["totalMinionsKilled"] + me["neutralMinionsKilled"])
                match_done = True
                if info.get("queueId") != 420:
                    rank_done = True  # no es solo/duo: no hay LP que esperar
        if rank_done and match_done:
            break
    upd(ready=True)
    coach_review(s)


# --------------------- Actividad: juego actual + música ---------------------
# Juego: lee SOLO el proceso/título de la ventana en primer plano (necesita psutil).
# Música: sesión multimedia de Windows (la misma que muestra el control de volumen).
#   pip install winrt-runtime winrt-Windows.Media.Control winrt-Windows.Foundation winrt-Windows.Foundation.Collections
DEFAULT_GAMES = {
    "leagueclientux.exe": "League of Legends", "league of legends.exe": "League of Legends",
    "valorant-win64-shipping.exe": "VALORANT", "cs2.exe": "Counter-Strike 2", "dota2.exe": "Dota 2",
    "fortniteclient-win64-shipping.exe": "Fortnite", "gta5.exe": "GTA V", "eldenring.exe": "Elden Ring",
    "robloxplayerbeta.exe": "Roblox", "aomx.exe": "Age of Mythology",
    "aomrt_s.exe": "Age of Mythology: Retold", "minecraft.windows.exe": "Minecraft",
}
TITLE_RULES = {"minecraft": "Minecraft", "age of mythology": "Age of Mythology"}
DEFAULT_IGNORE = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "explorer.exe", "code.exe",
    "notepad.exe", "cmd.exe", "powershell.exe", "windowsterminal.exe", "python.exe", "pythonw.exe",
    "discord.exe", "spotify.exe", "vlc.exe", "steamwebhelper.exe", "steam.exe", "taskmgr.exe",
    "applicationframehost.exe", "obs64.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "lockapp.exe", "youtube music.exe", "youtube-music.exe",
}
GAMES = {**DEFAULT_GAMES, **{k.lower(): v for k, v in CFG.get("GAMES", {}).items()}}
IGNORE = DEFAULT_IGNORE | {x.lower() for x in CFG.get("IGNORE", [])}
MUSIC_FILTER = [x.lower() for x in CFG.get("MUSIC_FILTER", [])]  # ej. ["chrome", "youtube"]; vacío = cualquiera
_warned = set()


def warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        log(msg)


def foreground():
    """(exe, título, pantalla_completa) de la ventana activa. Solo lectura."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd, buf, 256)
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    full = (r.right - r.left) >= u.GetSystemMetrics(0) and (r.bottom - r.top) >= u.GetSystemMetrics(1)
    try:
        exe = psutil.Process(pid.value).name().lower()
    except Exception:
        exe = ""
    return exe, buf.value, full


def detect_game():
    try:
        fg = foreground()
        if fg:
            exe, title, full = fg
            if exe in GAMES:
                return GAMES[exe]
            if exe not in IGNORE:
                for k, name in TITLE_RULES.items():
                    if k in title.lower():
                        return name
                if full:
                    return title.strip() or exe.rsplit(".", 1)[0]
        for p in psutil.process_iter(["name"]):  # juego conocido abierto en segundo plano
            n = (p.info.get("name") or "").lower()
            if n in GAMES and "league" not in n:
                return GAMES[n]
    except Exception as e:
        warn_once("game", f"detección de juego falló: {e}")
    return None


async def _smtc():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    mgr = await M.request_async()
    for s in mgr.get_sessions():
        if int(s.get_playback_info().playback_status) != 4:  # 4 = reproduciendo
            continue
        app = s.source_app_user_model_id or ""
        if MUSIC_FILTER and not any(f in app.lower() for f in MUSIC_FILTER):
            continue
        p = await s.try_get_media_properties_async()
        if p.title:
            out = {"title": p.title, "artist": p.artist or "", "album": p.album_title or "", "app": app}
            try:
                tl = s.get_timeline_properties()
                out.update(dur=(tl.end_time - tl.start_time).total_seconds(), pos=tl.position.total_seconds(),
                           pos_ts=tl.last_updated_time.timestamp())
            except Exception:
                pass
            key = f"{p.title}|{p.artist}"
            if key != COVER["key"]:
                COVER.update(key=key, bytes=b"", v=COVER["v"] + 1, tries=0)
            if not COVER["bytes"] and COVER.get("tries", 0) < 10:   # el navegador a veces publica la imagen unos segundos después del título
                COVER["tries"] = COVER.get("tries", 0) + 1
                try:
                    await _read_thumb(p.thumbnail)
                except Exception as e:
                    warn_once("cover", f"sin carátula ({e}). Instala: pip install winrt-Windows.Storage.Streams")
            if COVER["bytes"]:
                out["cover"] = f"/cover?v={COVER['v']}"
            return out
    return None


def now_playing():
    if os.name != "nt":
        return None
    try:
        return asyncio.run(_smtc())
    except ImportError:
        warn_once("music", "Música desactivada. Instala: pip install winrt-runtime "
                  "winrt-Windows.Media.Control winrt-Windows.Foundation winrt-Windows.Foundation.Collections")
    except Exception as e:
        warn_once("music2", f"lectura de música falló: {e}")
    return None


def activity_loop(demo=False):
    if not demo and not psutil:
        warn_once("psutil", "Detección de juego desactivada: pip install psutil")
    while True:
        if demo:
            act = {"game": "Age of Mythology",
                   "music": {"title": "Nightcall", "artist": "Kavinsky", "album": "OutRun", "app": "demo",
                             "dur": 258, "pos": time.time() % 258, "pos_ts": time.time()}}
        else:
            act = {"game": detect_game() if (psutil and os.name == "nt") else None,
                   "music": now_playing()}
        m = act.get("music")
        with LOCK:
            STATE["activity"] = act
            if m:
                h = STATE["history"]
                if not h or (h[0]["title"], h[0]["artist"]) != (m["title"], m["artist"]):
                    h.insert(0, {"title": m["title"], "artist": m["artist"]})
                    del h[6:]
        time.sleep(3)


# ---------- Escenas, Pomodoro/tareas, arte, clima, carátula y control web ----------
SCENES, SCENE_T = STATE["scenes"], {"t": time.time()}
ART_DIR, TASKS_FILE = BASE / "art", BASE / "tasks.json"
ART_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
COVER = {"bytes": b"", "mime": "image/jpeg", "v": 0, "key": ""}
NETPREV = {"io": None, "t": 0.0}
POMO = {"mode": "idle", "end": None, "left": None, "done": 0,
        "work": int(CFG.get("POMO_WORK", 25)) * 60, "brk": int(CFG.get("POMO_BREAK", 5)) * 60}


async def _read_thumb(ref):
    if not ref:
        return
    from winrt.windows.storage.streams import DataReader
    st = await ref.open_read_async()
    if not st.size or st.size > 3_000_000:
        return
    rd = DataReader(st)
    await rd.load_async(st.size)
    buf = bytearray(st.size)
    rd.read_bytes(buf)
    COVER.update(bytes=bytes(buf), mime=st.content_type or "image/jpeg")


def scene_set(name):
    if name in SCENES:
        with LOCK:
            STATE["scene"] = name
        SCENE_T["t"] = time.time()


def scene_next():
    cur = STATE["scene"]
    for i in range(1, len(SCENES) + 1):
        n = SCENES[(SCENES.index(cur) + i) % len(SCENES)] if cur in SCENES else SCENES[0]
        if (n == "art" and not STATE["art"]["files"]) or n == "cinema":
            continue
        return scene_set(n)


def hk_next():
    """F9: en partida cambia duelo/tabla; en reposo cambia de escena."""
    (next_view if STATE["mode"] == "ingame" else scene_next)()


def scene_loop():
    while True:
        time.sleep(1)
        secs = float(PREFS.get("scene_secs", 0))
        if secs > 0 and STATE["mode"] == "idle" and not STATE["summary"] and time.time() - SCENE_T["t"] >= secs:
            scene_next()


def pomo_pub():
    with LOCK:
        STATE["focus"] = {**POMO, "running": POMO["end"] is not None}


def pomo_toggle():
    now = time.time()
    if POMO["mode"] == "idle":
        POMO.update(mode="work", end=now + POMO["work"], left=None)
    elif POMO["end"] is not None:
        POMO.update(left=max(0, POMO["end"] - now), end=None)
    else:
        POMO.update(end=now + (POMO["left"] or 0), left=None)
    pomo_pub()


def pomo_skip():
    to_break = POMO["mode"] == "work"
    POMO.update(mode="break" if to_break else "work", end=time.time() + POMO["brk" if to_break else "work"], left=None)
    pomo_pub()


def pomo_reset():
    POMO.update(mode="idle", end=None, left=None)
    pomo_pub()


def pomo_loop():
    while True:
        time.sleep(1)
        if POMO["end"] and time.time() >= POMO["end"]:
            if POMO["mode"] == "work":
                POMO["done"] += 1
            pomo_skip()
            log("Pomodoro:", POMO["mode"])
            if STATE["mode"] == "idle":
                scene_set("focus")


def tasks_save():
    if not STATE["demo"]:
        TASKS_FILE.write_text(json.dumps(STATE["tasks"], ensure_ascii=False), encoding="utf-8")


# ============ v4: ajustes, feeds (GitHub / HN / modelos IA / Minecraft) y automatización ============
import struct

PREFS = {"h12": bool(CFG.get("CLOCK_12H", True)), "bright": 100, "night_dim": False, "auto_schedule": False,
         "scene_secs": int(CFG.get("SCENE_SECS", 0) or 0), "hidden": []}
SECTIONS = [("fleet", "Baterías", "Inicio"), ("rank", "Rango y LP", "Inicio"), ("wx", "Clima", "Inicio"),
            ("sys", "Sistema y red", "Inicio"), ("now", "Ahora / música", "Inicio"), ("side", "Panel lateral", "Inicio"),
            ("quote", "Frases de ánimo", "Inicio y Ciudad"), ("mc", "Minecraft", "Inicio y Dev"),
            ("map", "Mapa", "Ciudad"), ("food", "Comida", "Ciudad"), ("todo", "Qué hacer", "Ciudad"),
            ("models", "Modelos del día", "IA local"), ("facts", "Sabías que…", "IA local"), ("guide", "Guía de IA", "IA local"),
            ("github", "GitHub destacados", "Dev"), ("hn", "Noticias tech", "Dev"), ("releases", "Lanzamientos", "Dev")]
STATE["prefs"], STATE["sec_list"] = PREFS, [{"id": a, "label": b, "scene": c} for a, b, c in SECTIONS]
STATE["feeds"] = {"github": [], "hn": [], "models": [], "facts": [], "releases": [], "mc": {"configured": False}, "ts": {}}
STATE["seed"], STATE["bright"], STATE["gpu_info"] = int(time.time()) % 100000, 100, {"name": "GPU", "vram": 8.0}
STATE["map"] = {"lat": float(CFG.get("MAP_LAT", CFG.get("LAT", -12.05))), "lon": float(CFG.get("MAP_LON", CFG.get("LON", -77.04))),
                "zoom": int(CFG.get("MAP_ZOOM", 13)), "name": str(CFG.get("MAP_NAME", "Lima, Perú")), "platform": str(CFG.get("PLATFORM", "")).upper()}
def _tile_url():
    t = str(CFG.get("MAP_TILE_URL") or "https://{s}.basemaps.cartocdn.com/rastertiles/dark_all/{z}/{x}/{y}.png")
    k = str(CFG.get("MAP_KEY") or "")
    if "{key}" in t:
        return t.replace("{key}", k)
    return t + (("&" if "?" in t else "?") + "key=" + k if k else "")


STATE["map"]["tiles"], STATE["map"]["attrib"] = _tile_url(), str(CFG.get("MAP_ATTRIB") or "© OpenStreetMap · © CARTO")
SCHEDULE = CFG.get("SCHEDULE") or [["06:00", "hud"], ["12:00", "city"], ["15:00", "dev"], ["18:00", "hud"], ["21:00", "ia"], ["23:00", "art"]]
AUTO, FEED_KICK, _GPU = {"last": None}, threading.Event(), {}
FEED_EVERY = {"gh": 3 * 3600, "hn": 1800, "hf": 2 * 3600, "rel": 3 * 3600, "mc": 30}
PREF_RULES = {"h12": bool, "night_dim": bool, "auto_schedule": bool, "bright": (10, 100), "scene_secs": (0, 3600)}
KNOWN = [("Llama 3.1 8B", 8.0), ("Mistral 7B", 7.2), ("Gemma 2 9B", 9.2), ("Qwen2.5 14B", 14.7), ("Phi-4 14B", 14.7),
         ("Qwen2.5 32B", 32.5), ("Llama 3.3 70B", 70.6)]


def bright_update():
    b = PREFS["bright"]
    h = tz_dt().hour
    if PREFS["night_dim"] and (h >= 23 or h < 6):
        b = min(b, 40)
    STATE["bright"] = b


def hub_cmd(c):
    """Ajustes finos: preferencias, paneles visibles, sugerencias, feeds y Minecraft. True si el comando era suyo."""
    k = c.get("cmd", "")
    if k == "pref_set":
        key, val, rule = c.get("key"), c.get("value"), PREF_RULES.get(c.get("key"))
        try:
            with LOCK:
                if rule is bool:
                    PREFS[key] = bool(val)
                elif rule:
                    PREFS[key] = max(rule[0], min(rule[1], int(float(val))))
        except (ValueError, TypeError):
            return True
        bright_update()
        extra_save()
        return True
    if k == "sec_toggle":
        sid = c.get("id")
        if sid in {s[0] for s in SECTIONS}:
            with LOCK:
                h = PREFS["hidden"]
                h.remove(sid) if sid in h else h.append(sid)
            extra_save()
        return True
    if k == "picks_shuffle":
        STATE["seed"] = (STATE["seed"] + 7919) % 1000003
        return True
    if k == "feeds_refresh":
        FEED_KICK.set()
        return True
    if k == "mc_check":
        threading.Thread(target=mc_refresh, daemon=True).start()
        return True
    return False


def auto_loop():
    """Automatiza el brillo nocturno y, si lo activas, cambia de escena según la hora (SCHEDULE)."""
    while True:
        time.sleep(20)
        bright_update()
        STATE["gpu_info"] = {"name": gpu_name(), "vram": vram_gb()}
        if not PREFS["auto_schedule"] or STATE["mode"] != "idle" or STATE["summary"]:
            continue
        now, sched = tz_dt().strftime("%H:%M"), sorted(SCHEDULE)
        cur = next((e for e in reversed(sched) if e[0] <= now), sched[-1])
        key = (tz_dt().strftime("%Y-%m-%d"), cur[0])
        if AUTO["last"] != key and cur[1] in SCENES and not (cur[1] == "art" and not STATE["art"]["files"]):
            AUTO["last"] = key
            scene_set(cur[1])


# ---- IA local: modelos en tendencia (Hugging Face) y qué cabe en tu GPU ----
def vram_gb():
    g = (STATE.get("sys") or {}).get("gpu")
    return round(g["vram_total"], 1) if g else float(CFG.get("GPU_VRAM_GB", 8))


def gpu_name():
    if CFG.get("GPU_NAME"):
        return str(CFG["GPU_NAME"])
    if STATE["demo"]:
        return "RTX 4060"
    if "n" not in _GPU:
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                                 timeout=3, creationflags=NOWIN).stdout.strip().splitlines()[0]
            _GPU["n"] = out.replace("NVIDIA ", "").replace("GeForce ", "")
        except Exception:
            _GPU["n"] = "GPU"
    return _GPU["n"]


def fit_info(p, vram):
    need = p * 0.6 + 1.2   # Q4_K_M ≈ 0.6 GB por cada mil millones de parámetros + ~1.2 GB de contexto
    st = "ok" if need <= vram * 0.9 else "tight" if need <= vram * 1.3 else "no"
    return {"fit": st, "q4_gb": round(p * 0.6, 1), "need_gb": round(need, 1)}


def make_facts(vram, gpu):
    verd = {"ok": "cabe entero con holgura", "tight": "solo corre repartido con la RAM (más lento)", "no": "no es realista en esa GPU"}
    facts = []
    for name, p in KNOWN:
        fi = fit_info(p, vram)
        facts.append(f"{name} en Q4 pesa ~{fi['q4_gb']:.1f} GB: {verd[fi['fit']]} en tu {gpu} ({vram:.0f} GB).")
    facts += ["Cuantizar de FP16 a Q4 reduce el tamaño unas 4 veces, con una pérdida de calidad pequeña en la mayoría de usos.",
              "Un contexto largo gasta VRAM extra (KV cache): 32K tokens pueden sumar varios GB.",
              "Un modelo MoE como Qwen3-30B-A3B activa ~3B parámetros por token, pero necesitas memoria para los ~30B.",
              f"llama.cpp puede repartir capas entre la GPU y la RAM con -ngl: así corren modelos más grandes que tus {vram:.0f} GB, pero más lento.",
              f"Con {vram:.0f} GB de VRAM, un modelo de 7–8B en Q4 suele rendir mejor que uno de 14B repartido con la RAM."]
    return facts


def _params_from_name(mid):
    m = re.search(r"(?<![\w.])(\d+(?:\.\d+)?)[bB](?![a-zA-Z])", mid.split("/")[-1])
    return float(m.group(1)) if m else None


def fetch_models():
    url = ("https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=40&pipeline_tag=text-generation"
           "&expand%5B%5D=safetensors&expand%5B%5D=downloads&expand%5B%5D=likes&expand%5B%5D=trendingScore")
    j = get_json(url, timeout=15)
    vram, out = vram_gb(), []
    for m in j:
        mid = m.get("id") or m.get("modelId") or ""
        total = (m.get("safetensors") or {}).get("total")
        p = total / 1e9 if total else _params_from_name(mid)
        if not mid or (p and p > 400):
            continue
        row = {"name": mid.split("/")[-1][:34], "author": mid.split("/")[0][:18], "params": round(p, 1) if p else None,
               "likes": m.get("likes", 0), "dl": m.get("downloads", 0)}
        row.update(fit_info(p, vram) if p else {"fit": "?"})
        out.append(row)
        if len(out) >= 8:
            break
    if out:
        with LOCK:
            STATE["feeds"]["models"] = out
            STATE["feeds"]["facts"] = make_facts(vram, gpu_name())


# ---- GitHub: destacados, tus proyectos y lanzamientos ----
def _date(days):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))


def gh_get(path):
    h = {"Accept": "application/vnd.github+json"}
    if CFG.get("GITHUB_TOKEN"):
        h["Authorization"] = "Bearer " + str(CFG["GITHUB_TOKEN"])
    return get_json("https://api.github.com" + path, h, timeout=12)


def _repo(r):
    return {"name": r["full_name"], "desc": (r.get("description") or "")[:100], "stars": r["stargazers_count"], "lang": r.get("language") or ""}


def fetch_github():
    qs = CFG.get("GH_QUERIES") or [{"title": "Nuevos de la semana", "q": "created:>{d7} stars:>150"},
                                   {"title": "IA local activa", "q": "topic:llm pushed:>{d14} stars:>2000"},
                                   {"title": "Python del mes", "q": "language:python created:>{d30} stars:>300"}]
    out = []
    for item in qs[:5]:
        q = item["q"]
        for k, d in (("{d7}", 7), ("{d14}", 14), ("{d30}", 30)):
            q = q.replace(k, _date(d))
        try:
            j = gh_get("/search/repositories?q=" + parse.quote(q, safe=":>") + "&sort=stars&order=desc&per_page=6")
            out.append({"title": item.get("title", "GitHub"), "repos": [_repo(r) for r in j["items"]]})
        except Exception as e:
            warn_once("gh", f"GitHub: {e}")
        time.sleep(1)  # la búsqueda sin token permite ~10 por minuto
    user = CFG.get("GITHUB_USER")
    if user:
        try:
            out.append({"title": f"Tus proyectos · {user}", "repos": [_repo(r) for r in gh_get(f"/users/{parse.quote(str(user))}/repos?sort=updated&per_page=6")]})
        except Exception as e:
            warn_once("ghu", f"GitHub usuario: {e}")
    if out:
        with LOCK:
            STATE["feeds"]["github"] = out


def fetch_releases():
    out = []
    for r in (CFG.get("GH_RELEASES") or ["ollama/ollama", "ggml-org/llama.cpp"])[:8]:
        try:
            j = gh_get(f"/repos/{r}/releases/latest")
            out.append({"repo": r, "tag": j.get("tag_name", "?"), "date": (j.get("published_at") or "")[:10]})
        except Exception as e:
            warn_once("rel" + r, f"lanzamientos {r}: {e}")
    if out:
        with LOCK:
            STATE["feeds"]["releases"] = out


def fetch_hn():
    base = "https://hacker-news.firebaseio.com/v0/"
    ids = get_json(base + "topstories.json", timeout=10)[:8]

    def one(i):
        try:
            j = get_json(f"{base}item/{i}.json", timeout=10)
            host = re.sub(r"^www\.", "", parse.urlparse(j.get("url", "")).netloc)
            return {"title": j.get("title", "")[:110], "score": j.get("score", 0), "comments": j.get("descendants", 0), "host": host}
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=4) as ex:
        items = [x for x in ex.map(one, ids) if x]
    if items:
        with LOCK:
            STATE["feeds"]["hn"] = items


# ---- Minecraft: ping oficial del protocolo (sin librerías) + estado de Pterodactyl ----
def _vi(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _rvi(s):
    n = shift = 0
    while True:
        b = s.recv(1)
        if not b:
            raise ConnectionError("conexión cerrada")
        n |= (b[0] & 0x7F) << shift
        shift += 7
        if not b[0] & 0x80:
            return n
        if shift > 35:
            raise ValueError("varint inválido")


def mc_ping(host, port=25565, timeout=4):
    t0 = time.time()
    with socket.create_connection((host, int(port)), timeout) as s:
        s.settimeout(timeout)
        h = host.encode()
        pkt = b"\x00" + _vi(765) + _vi(len(h)) + h + struct.pack(">H", int(port)) + _vi(1)
        s.sendall(_vi(len(pkt)) + pkt + b"\x01\x00")
        _rvi(s)
        _rvi(s)
        n = _rvi(s)
        if n > 200000:
            raise ValueError("respuesta demasiado grande")
        data = b""
        while len(data) < n:
            chunk = s.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        ms = round((time.time() - t0) * 1000)
    j = json.loads(data.decode("utf-8", "ignore"))
    d = j.get("description", "")
    if isinstance(d, dict):
        d = d.get("text", "") or "".join(e.get("text", "") for e in d.get("extra", []))
    pl = j.get("players", {})
    return {"online": True, "players": pl.get("online", 0), "max": pl.get("max", 0),
            "version": str(j.get("version", {}).get("name", ""))[:20], "motd": re.sub("§.", "", str(d))[:60], "ms": ms}


def ptero_status():
    cfg = CFG.get("PTERODACTYL") or {}
    if not (cfg.get("url") and cfg.get("server_id") and cfg.get("api_key")):
        return None
    j = get_json(f"{str(cfg['url']).rstrip('/')}/api/client/servers/{cfg['server_id']}/resources",
                 {"Authorization": "Bearer " + str(cfg["api_key"]), "Accept": "application/vnd.pterodactyl.v1+json"}, timeout=8)
    a = j["attributes"]
    r = a.get("resources", {})
    return {"state": a.get("current_state", "?"), "cpu": round(r.get("cpu_absolute", 0), 1),
            "mem_mb": round(r.get("memory_bytes", 0) / 1048576), "uptime_s": round(r.get("uptime", 0) / 1000)}


def mc_refresh():
    cfg, pt = CFG.get("MINECRAFT") or {}, CFG.get("PTERODACTYL") or {}
    if not (cfg.get("host") or pt.get("url")):
        return
    res = {"configured": True, "ts": time.time()}
    if cfg.get("host"):
        try:
            res.update(mc_ping(cfg["host"], cfg.get("port", 25565)))
        except Exception:
            res["online"] = False
    try:
        res["ptero"] = ptero_status()
    except Exception as e:
        res["ptero"] = {"state": "sin acceso", "error": str(e)[:80]}
    if "online" not in res:
        res["online"] = bool(res.get("ptero")) and res["ptero"].get("state") == "running"
    prev = STATE["feeds"].get("mc", {})
    with LOCK:
        STATE["feeds"]["mc"] = res
    if prev.get("configured") and prev.get("online") is not None and prev["online"] != res["online"]:
        toast("Minecraft " + ("ONLINE" if res["online"] else "OFFLINE"), str(cfg.get("name", "tu servidor")))


def feed_loop():
    last = {k: 0.0 for k in FEED_EVERY}
    tasks = {"gh": fetch_github, "hn": fetch_hn, "hf": fetch_models, "rel": fetch_releases, "mc": mc_refresh}
    while True:
        forced = FEED_KICK.is_set()
        FEED_KICK.clear()
        for k, fn in tasks.items():
            if forced or time.time() - last[k] >= FEED_EVERY[k]:
                last[k] = time.time()
                try:
                    fn()
                    STATE["feeds"]["ts"][k] = time.time()
                except Exception as e:
                    warn_once("feed" + k, f"feed {k}: {e}")
        FEED_KICK.wait(10)


def demo_feeds():
    f, vram = STATE["feeds"], 8.0
    R = lambda n, d, s, l: {"name": n, "desc": d, "stars": s, "lang": l}
    f["github"] = [{"title": "Nuevos de la semana", "repos": [R("autor/agente-local", "Agente que corre 100% en tu PC con modelos GGUF", 4210, "Python"),
                                                              R("estudio/hud-ciber", "Dashboards ambientales para proyector y pared", 1890, "JavaScript"),
                                                              R("lab/mini-rag", "RAG local en 300 líneas, sin dependencias pesadas", 1320, "Python"),
                                                              R("dev/panel-servers", "Monitor de servidores minimalista", 940, "Go")]},
                   {"title": "IA local activa", "repos": [R("ollama/ollama", "Ejecuta modelos de lenguaje en local", 150000, "Go"),
                                                         R("ggml-org/llama.cpp", "Inferencia LLM en C/C++", 90000, "C++")]}]
    f["hn"] = [{"title": "Show HN: un HUD ciberpunk para tu pared", "score": 312, "comments": 88, "host": "github.com"},
               {"title": "Cómo correr un LLM de 8B en una GPU de 8 GB", "score": 201, "comments": 64, "host": "blog.example.com"},
               {"title": "Pterodactyl 1.12: novedades", "score": 120, "comments": 21, "host": "pterodactyl.io"}]
    f["models"] = [dict(name=n, author=a, params=p, likes=l, dl=d, **fit_info(p, vram)) for n, a, p, l, d in (
        ("Llama-3.1-8B-Instruct", "meta-llama", 8.0, 4200, 2100000), ("Qwen2.5-14B-Instruct", "Qwen", 14.7, 1900, 900000),
        ("gemma-2-9b-it", "google", 9.2, 1500, 700000), ("Mistral-7B-Instruct", "mistralai", 7.2, 2300, 1500000),
        ("Llama-3.3-70B-Instruct", "meta-llama", 70.6, 2600, 800000))]
    f["facts"] = make_facts(vram, "RTX 4060")
    f["releases"] = [{"repo": "ollama/ollama", "tag": "v0.9.0", "date": tz_dt().strftime("%Y-%m-%d")}, {"repo": "ggml-org/llama.cpp", "tag": "b5000", "date": tz_dt().strftime("%Y-%m-%d")}]
    f["mc"] = {"configured": True, "online": True, "players": 3, "max": 20, "version": "1.20.1", "motd": "Servidor Fabric", "ms": 42,
               "ptero": {"state": "running", "cpu": 38.5, "mem_mb": 3120, "uptime_s": 7260}, "ts": time.time()}


def hub_boot(demo):
    bright_update()
    STATE["gpu_info"] = {"name": gpu_name(), "vram": vram_gb()}
    STATE["feeds"]["facts"] = make_facts(vram_gb(), gpu_name())
    if demo:
        demo_feeds()
    threading.Thread(target=auto_loop, daemon=True).start()
    if not demo:
        threading.Thread(target=feed_loop, daemon=True).start()


# ================= v3: almacenamiento, recordatorios y Gemini coach =================
EXTRA_FILE = BASE / "extra_state.json"
STORAGE, REMS = {}, []
STATE["storage"], STATE["reminders"], STATE["coach"] = STORAGE, [], None
STATE["coach_on"], STATE["coach_key"], STATE["rank_err"] = False, False, None


def set_rank_err(msg):
    with LOCK:
        STATE["rank_err"] = msg


def extra_save():
    if STATE["demo"]:
        return
    try:
        EXTRA_FILE.write_text(json.dumps({"storage": STORAGE, "prefs": PREFS, "reminders": [r for r in REMS if r["kind"] != "in"]},
                                         ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log("extra_save:", e)


# ---- almacenamiento del teléfono (lo envía un Atajo o se escribe a mano desde /remote) ----
def storage_update(dev, free, total=None):
    key = re.sub(r"[^a-z0-9]", "", str(dev).lower())
    dev = next((d for d in DEVS if key.startswith(d[:4])), None)
    if not dev:
        raise ValueError("device debe ser iphone, quest2 o ipad")
    free = max(0.0, float(free))
    total = float(total) if total not in (None, "") else (STORAGE.get(dev, {}).get("total_gb") or (CFG.get("STORAGE_TOTAL_GB") or {}).get(dev))
    if total:
        free = min(free, float(total))
    with LOCK:
        STORAGE[dev] = {"free_gb": round(free, 1), "total_gb": round(float(total), 1) if total else None, "storage_ts": time.time()}
    log(f"Almacenamiento {DN.get(dev, dev)}: {free:.1f} GB libres" + (f" de {float(total):.0f}" if total else ""))
    extra_save()


# ---- recordatorios y temporizadores (no molestan durante una partida) ----
def _next_at(hhmm, now):
    h, m = (int(x) for x in hhmm.split(":")[:2])
    c = tz_dt(now).replace(hour=h, minute=m, second=0, microsecond=0).timestamp()
    return c if c > now else c + 86400


def rem_pub():
    out = []
    for r in sorted(REMS, key=lambda x: x["next"]):
        lab = {"at": f'{r.get("time", "")}{" diario" if r.get("daily") else ""}', "every": f'cada {r.get("minutes")} min',
               "in": f'en {max(1, round((r["next"] - time.time()) / 60))} min'}[r["kind"]]
        out.append({"id": r["id"], "text": r["text"], "label": lab, "kind": r["kind"], "next": r["next"]})
    with LOCK:
        STATE["reminders"] = out


def rem_cmd(c):
    k, now = c.get("cmd"), time.time()
    if k == "rem_del":
        REMS[:] = [r for r in REMS if r["id"] != c.get("id")]
    elif k == "rem_add" and len(REMS) < 20:
        text, kind = str(c.get("text", "")).strip()[:60], c.get("kind")
        if not text:
            return
        r = {"id": max([x["id"] for x in REMS] + [0]) + 1, "text": text, "kind": kind}
        try:
            if kind == "at":
                r.update(time=str(c.get("time", ""))[:5], daily=bool(c.get("daily", True)))
                r["next"] = _next_at(r["time"], now)
            elif kind in ("in", "every"):
                mins = max(1, min(1440, int(float(c.get("minutes", 0)))))
                r.update(minutes=mins, next=now + mins * 60)
            else:
                return
        except (ValueError, TypeError):
            return
        REMS.append(r)
    rem_pub()
    extra_save()


def rem_loop():
    n = 0
    while True:
        time.sleep(5)
        n += 1
        now, changed = time.time(), False
        for r in list(REMS):
            if r["next"] > now:
                continue
            if STATE["mode"] == "ingame":        # no molestar mientras juegas
                r["next"] = now + 30
                continue
            toast("⏰ " + r["text"], tz_dt().strftime("%H:%M"))
            log("Recordatorio:", r["text"])
            changed = True
            if r["kind"] == "every":
                r["next"] = now + r["minutes"] * 60
            elif r["kind"] == "at" and r.get("daily"):
                r["next"] = _next_at(r["time"], now + 61)
            else:
                REMS.remove(r)
        if changed or n % 12 == 0:
            rem_pub()
        if changed:
            extra_save()


# ---- Gemini coach: solo guía estática de matchup (al empezar) y repaso (al terminar) ----
COACH = {"last": 0.0, "calls": 0, "n": 0, "model": None}
GEMINI_FALLBACK = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-2.5-flash"]   # los nombres cambian: se prueban en orden
COACH_SYS = ("Eres un coach de League of Legends. Responde en español, directo y breve (máximo 90 palabras), en 3 viñetas que "
             "empiecen con '•'. Habla solo de conceptos generales de matchup y composición: rol de cada campeón, ventanas de poder "
             "habituales y qué evitar. Nunca des consejos tácticos en tiempo real. Nunca afirmes cooldowns, hechizos de invocador, objetos "
             "del rival ni estadísticas que no se te hayan dado. Si no estás seguro, dilo. Es una sugerencia, no una verdad.")
DEMO_COACH = {"matchup": "• Ahri gana la línea con movilidad: respeta su poder en nivel 2-3 y no pelees sin tu encanto.\n• Zed busca el all-in: guarda tu escape para cuando use sus sombras.\n• Empuja y rota: llega antes que él al medio y usa esa ventaja.",
              "review": "• Probablemente salió bien: tu KDA muestra que participaste en peleas clave.\n• A mejorar: sube el CS por minuto con mejores oleadas.\n• Para practicar: 10 minutos de last-hit en Herramienta de Práctica."}


def gemini_key():
    return os.getenv("GEMINI_API_KEY") or str(CFG.get("GEMINI_API_KEY", ""))


def coach_enabled():
    return bool(CFG.get("ENABLE_GEMINI_COACH")) or STATE["demo"]


def ask_gemini(prompt, system=COACH_SYS):
    """Consulta REST a Google AI Studio con la librería estándar. La key va en cabecera, no en la URL."""
    key = gemini_key()
    if not key:
        raise RuntimeError("Falta la Gemini API Key: abre «Configuración» desde el icono de CyberHUD (bandeja)")
    models = []
    for m in (COACH["model"], CFG.get("GEMINI_MODEL")) + tuple(GEMINI_FALLBACK):
        if m and m not in models:
            models.append(m)
    body = json.dumps({"systemInstruction": {"parts": [{"text": system}]},
                       "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.6, "maxOutputTokens": 1024}}).encode("utf-8")
    last = None
    for m in models:
        req = request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", data=body, method="POST",
                              headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with request.urlopen(req, timeout=25) as r:
                j = json.loads(r.read().decode("utf-8"))
            txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"]).strip()
            if txt:
                if COACH["model"] != m:
                    log("Gemini coach usa el modelo:", m)
                COACH["model"] = m
                return txt
            last = "respuesta vacía"
        except error.HTTPError as e:
            raw = e.read().decode("utf-8", "ignore")[:300]
            if e.code in (401, 403) or "API key" in raw:
                raise RuntimeError("Gemini rechazó la key: revisa GEMINI_API_KEY")
            if e.code == 429:
                raise RuntimeError("Gemini: límite de uso alcanzado, reintenta más tarde")
            last = f"HTTP {e.code}"
            if e.code in (400, 404):
                continue                      # modelo retirado o nombre inválido: se prueba el siguiente
            raise RuntimeError(f"Gemini respondió HTTP {e.code}")
        except Exception as e:
            raise RuntimeError(f"Sin conexión con Gemini ({e})")
    raise RuntimeError(f"Ningún modelo de Gemini respondió ({last}). Ajusta GEMINI_MODEL")


def coach_run(kind, prompt, title):
    now = time.time()
    if now - COACH["last"] < 15 or COACH["calls"] >= 5:
        return
    COACH.update(last=now, n=COACH["n"] + 1, calls=COACH["calls"] + 1)
    cid = COACH["n"]
    with LOCK:
        STATE["coach"] = {"id": cid, "kind": kind, "title": title, "ts": now, "text": "", "loading": True, "error": None}
    try:
        if STATE["demo"]:
            time.sleep(1.5)
            res = {"text": DEMO_COACH[kind], "loading": False}
        else:
            res = {"text": ask_gemini(prompt)[:700], "loading": False}
    except Exception as e:
        log("Gemini coach:", e)
        res = {"error": str(e)[:160], "loading": False}
    with LOCK:
        if STATE["coach"] and STATE["coach"]["id"] == cid:
            STATE["coach"].update(res)


def coach_matchup(game):
    if not coach_enabled():
        return
    me, lane = game["me"], game.get("lane")
    ally = [p["champName"] for p in game["teams"]["ally"] if not p.get("me")]
    foe = [p["champName"] for p in game["teams"]["enemy"]]
    if game.get("aram") or not lane:
        p = (f"Modo: {game['mode']}. Mi campeón: {me['champName']}. Aliados: {', '.join(ally) or 'ninguno'}. Rivales: {', '.join(foe) or 'ninguno'}. "
             "Dame consejos de composición y de cómo jugar mi campeón en esta partida.")
        title = f"COMPOSICIÓN · {me['champName']}"
    else:
        p = (f"Modo: {game['mode']}. Mi campeón: {me['champName']} (línea {me.get('position') or 'desconocida'}). "
             f"Rival de línea: {lane['champName']}. Equipo rival: {', '.join(foe)}. Dame consejos del matchup de línea.")
        title = f"MATCHUP · {me['champName']} vs {lane['champName']}"
    threading.Thread(target=coach_run, args=("matchup", p, title), daemon=True).start()


def coach_review(s):
    if not coach_enabled():
        return
    res = {"Win": "victoria", "Lose": "derrota"}.get(s.get("result"), "desconocido")
    mins = max(1.0, s["dur"] / 60)
    lp = f", LP {s['lp_delta']:+d}" if s.get("lp_delta") is not None else ""
    p = (f"Revisión de mi partida. Campeón: {s['champName']}. Resultado: {res}. KDA {s['k']}/{s['d']}/{s['a']}. "
         f"CS {s['cs']} en {mins:.0f} min ({s['cs'] / mins:.1f}/min). Modo: {s['mode']}{lp}. "
         "Dame un repaso breve: 1 cosa que probablemente salió bien, 1 a mejorar y 1 para practicar, solo a partir de estos números.")
    threading.Thread(target=coach_run, args=("review", p, f"REPASO · {s['champName']}"), daemon=True).start()


def extra_boot(demo):
    STATE["coach_on"], STATE["coach_key"] = coach_enabled(), bool(gemini_key()) or demo
    if demo:
        STORAGE["iphone"] = {"free_gb": 41.5, "total_gb": 128.0, "storage_ts": time.time()}
        now = time.time()
        REMS.extend([{"id": 1, "text": "Tomar agua", "kind": "every", "minutes": 45, "next": now + 1800},
                     {"id": 2, "text": "Estirar la espalda", "kind": "at", "time": "18:30", "daily": True, "next": _next_at("18:30", now)}])
    else:
        try:
            d = json.loads(EXTRA_FILE.read_text(encoding="utf-8"))
            STORAGE.update(d.get("storage", {}))
            PREFS.update(d.get("prefs", {}))
            now = time.time()
            for r in d.get("reminders", []):
                r["next"] = _next_at(r["time"], now) if r["kind"] == "at" else now + r["minutes"] * 60
                REMS.append(r)
        except Exception:
            pass
    rem_pub()


BANNER = {"n": 0}
BANNERS = {"double": ("DOUBLE KILL", "prueba", "ally"), "penta": ("PENTAKILL", "prueba", "ally"),
           "baron": ("BARÓN ASEGURADO", "por tu equipo", "ally"), "enemy": ("TRIPLE KILL", "del rival", "enemy")}


def banner_test(kind):
    t, s, side = BANNERS.get(kind, BANNERS["double"])
    BANNER["n"] += 1
    with LOCK:
        STATE["banner"] = {"id": BANNER["n"], "title": t, "sub": s, "side": side}


def view_set(name):
    if name in ("duel", "table"):
        VIEW.update(cur=name, since=time.time())
        publish_view()


def api_denied(h):
    """Si hay REMOTE_TOKEN en config.json, las rutas /api/* exigen X-Token (o ?t=)."""
    tok = str(CFG.get("REMOTE_TOKEN", ""))
    if not tok:
        return False
    got = h.headers.get("X-Token") or parse.parse_qs(parse.urlsplit(h.path).query).get("t", [""])[0]
    if hmac.compare_digest(got.encode("utf-8"), tok.encode("utf-8")):
        return False
    b = b'{"ok": false, "error": "token"}'
    h.send_response(401)
    for k, v in (("Content-Type", "application/json"), ("Cache-Control", "no-store"), ("Content-Length", str(len(b)))):
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(b)
    time.sleep(0.5)  # frena fuerza bruta
    return True


def handle_cmd(c):
    k = c.get("cmd", "")
    if k.startswith("task_"):
        with LOCK:
            tasks = STATE["tasks"]
            if k == "task_add" and str(c.get("text", "")).strip() and len(tasks) < 12:
                tasks.append({"id": max([t["id"] for t in tasks] + [0]) + 1, "text": str(c["text"]).strip()[:80], "done": False})
            elif k == "task_toggle":
                for t in tasks:
                    if t["id"] == c.get("id"):
                        t["done"] = not t["done"]
            elif k == "task_del":
                STATE["tasks"] = [t for t in tasks if t["id"] != c.get("id")]
        tasks_save()
    elif k == "pomo_toggle":
        pomo_toggle()
    elif k == "pomo_skip":
        pomo_skip()
    elif k == "pomo_reset":
        pomo_reset()
    elif k == "scene":
        scene_set(c.get("name"))
    elif k == "art_next":
        art_next()
    elif k == "view_auto":
        toggle_auto()
    elif k == "hk_next":
        hk_next()
    elif k == "view_set":
        view_set(c.get("name"))
    elif k == "banner_test":
        banner_test(c.get("kind", "double"))
    elif k.startswith("rem_"):
        rem_cmd(c)
    elif k == "storage_set":
        try:
            storage_update(c.get("device"), c.get("free_gb"), c.get("total_gb"))
        except (ValueError, TypeError):
            pass
    elif k == "coach_refresh":
        g = STATE["game"]
        if g:
            coach_matchup(g)
    elif k == "coach_clear":
        with LOCK:
            STATE["coach"] = None
    elif hub_cmd(c):
        pass
    else:
        ext_cmd(c)


def art_scan():
    files = sorted(f.name for f in ART_DIR.iterdir() if f.suffix.lower() in ART_EXT) if ART_DIR.is_dir() else []
    with LOCK:
        a = STATE["art"]
        a["files"], a["idx"] = files, (a["idx"] % len(files) if files else 0)


def art_next():
    with LOCK:
        a = STATE["art"]
        if a["files"]:
            a["idx"] = (a["idx"] + 1) % len(a["files"])


def art_loop():
    n = 0
    while True:
        time.sleep(1)
        n += 1
        if n % 30 == 0:
            art_scan()
        if STATE["scene"] == "art" and STATE["mode"] == "idle" and n % int(CFG.get("ART_SECS", 30)) == 0:
            art_next()


def weather_loop():
    u = (f"https://api.open-meteo.com/v1/forecast?latitude={CFG['LAT']}&longitude={CFG['LON']}"
         "&current=temperature_2m,relative_humidity_2m,weather_code"
         "&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max"
         "&timezone=auto&forecast_days=3")
    while True:
        try:
            j = get_json(u, timeout=10)
            c, d = j["current"], j["daily"]
            w = {"temp": c["temperature_2m"], "hum": c["relative_humidity_2m"], "code": c["weather_code"],
                 "days": [{"date": d["time"][i], "max": d["temperature_2m_max"][i], "min": d["temperature_2m_min"][i],
                           "code": d["weather_code"][i], "rain": d["precipitation_probability_max"][i]}
                          for i in range(len(d["time"]))]}
            with LOCK:
                STATE["weather"] = w
        except Exception as e:
            warn_once("wx", f"clima falló: {e}")
        time.sleep(900)


def boot_modules(demo):
    try:
        tasks = [] if demo else json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except Exception:
        tasks = []
    STATE["tasks"] = tasks
    if demo:
        STATE["tasks"] = [{"id": 1, "text": "Probar el HUD", "done": True}, {"id": 2, "text": "Calibrar el proyector", "done": False},
                          {"id": 3, "text": "Subir arte a la carpeta art", "done": False}]
        STATE["history"] = [{"title": t, "artist": a} for t, a in (("Nightcall", "Kavinsky"), ("Resonance", "HOME"),
                                                                    ("Turbo Killer", "Carpenter Brut"), ("Sunset", "The Midnight"))]
        day = lambda i: tz_dt(time.time() + 86400 * i).strftime("%Y-%m-%d")
        STATE["weather"] = {"temp": 19, "hum": 82, "code": 3, "days": [
            {"date": day(i), "max": 21 + i, "min": 16, "code": 3, "rain": 10 * i} for i in range(3)]}
    art_scan()
    pomo_pub()


CONTROL_HTML = """<!DOCTYPE html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HUD control</title>
<style>body{background:#000;color:#bdf8ff;font:16px system-ui;margin:0;padding:14px}h2{color:#00F0FF;font-size:14px;letter-spacing:.12em;margin:20px 0 8px}
button{background:#021;border:1px solid #00F0FF;color:#00F0FF;padding:12px 14px;margin:3px;border-radius:6px;font-size:15px}button.m{border-color:#FF007F;color:#FF007F}
input{background:#000;border:1px solid #0b3b42;color:#fff;padding:12px;width:65%;font-size:15px;border-radius:6px}.t{display:flex;align-items:center;gap:6px;padding:6px 0;border-bottom:1px solid #0b3b42}.t span{flex:1}.d{text-decoration:line-through;opacity:.5}</style>
<h2>ESCENA</h2><div id=sc></div>
<h2>POMODORO</h2><div id=po></div><div><button onclick="c('pomo_toggle')">Iniciar / Pausa</button><button class=m onclick="c('pomo_skip')">Saltar</button><button class=m onclick="c('pomo_reset')">Reiniciar</button></div>
<h2>TAREAS</h2><div><input id=ti placeholder="Nueva meta"><button onclick="add()">+</button></div><div id=tl></div>
<h2>OTROS</h2><button onclick="c('art_next')">Siguiente arte</button><button onclick="c('view_auto')">Pausar/seguir rotación LoL</button>
<script>
const c=(cmd,x={})=>fetch('/api/cmd',{method:'POST',body:JSON.stringify({cmd,...x})}).then(load);
const add=()=>{const i=document.getElementById('ti');if(i.value.trim())c('task_add',{text:i.value});i.value=''};
async function load(){const S=await(await fetch('/state.json')).json();
sc.innerHTML=(S.scenes||[]).map(n=>`<button class="${n==S.scene?'':'m'}" onclick="c('scene',{name:'${n}'})">${n}</button>`).join('');
const f=S.focus||{};po.textContent=f.mode+(f.running?' (en marcha)':'')+' · pomodoros: '+f.done;
tl.innerHTML=(S.tasks||[]).map(t=>`<div class=t><span class="${t.done?'d':''}">${t.text.replace(/</g,'&lt;')}</span><button onclick="c('task_toggle',{id:${t.id}})">&#10003;</button><button class=m onclick="c('task_del',{id:${t.id}})">&#10005;</button></div>`).join('')}
load();setInterval(load,4000)</script></html>"""


# ------------------------------- Modo demo -------------------------------
def fake_live(t):
    """Demo: 10 s en reposo; luego 45 s de partida + 50 s de reposo (resumen). Ciclos impares = ARAM."""
    t -= 10
    if t < 0:
        return None
    cyc, c = divmod(t, 95)
    if c >= 45:
        return None
    g = int(c)

    def pl(n, champ, team, pos, k, d, a, cs):
        return {"riotIdGameName": n, "riotId": f"{n}#LAN", "championName": champ,
                "rawChampionName": "game_character_displayname_" + champ, "team": team, "position": pos,
                "level": 3 + g // 6, "scores": {"kills": k, "deaths": d, "assists": a, "creepScore": cs + g},
                "items": []}
    P = [pl("Jugador", "Ahri", "ORDER", "MIDDLE", 2 + g // 20, 1, 3, 40), pl("a2", "Ornn", "ORDER", "TOP", 0, 1, 2, 35),
         pl("a3", "Ezreal", "ORDER", "BOTTOM", 3, 2, 4, 50), pl("a4", "Thresh", "ORDER", "UTILITY", 0, 2, 6, 8),
         pl("a5", "LeeSin", "ORDER", "JUNGLE", 2, 1, 5, 30), pl("Rival", "Zed", "CHAOS", "MIDDLE", 1, 2 + g // 25, 0, 35),
         pl("e2", "Garen", "CHAOS", "TOP", 0, 1, 0, 30), pl("e3", "Lux", "CHAOS", "UTILITY", 0, 0, 2, 5),
         pl("e4", "Jinx", "CHAOS", "BOTTOM", 3, 1, 1, 38), pl("e5", "Amumu", "CHAOS", "JUNGLE", 1, 1, 4, 25)]
    ev = []
    if g > 8:
        ev.append({"EventName": "DragonKill", "EventTime": 120 + g, "DragonType": "Water", "KillerName": "Jugador"})
    if g > 16:
        ev.append({"EventName": "Multikill", "EventTime": 200 + g, "KillerName": "Rival", "KillStreak": 2})
    if g > 24:
        ev.append({"EventName": "TurretKilled", "EventTime": 300 + g, "TurretKilled": "Turret_T2_L_03_A", "KillerName": "Jugador"})
    if g > 32:
        ev.append({"EventName": "BaronKill", "EventTime": 400 + g, "KillerName": "e2"})
    if g > 40:
        ev.append({"EventName": "GameEnd", "EventTime": 480, "Result": "Win"})
    return {"activePlayer": {"riotIdGameName": "Jugador"},
            "gameData": {"gameTime": 300 + g * 10, "mapName": "Map11",
                         "gameMode": "ARAM" if int(cyc) % 2 else "CLASSIC"},
            "allPlayers": P, "events": {"Events": ev}}


# ----------------------------- Servidor HTTP local -----------------------------
# ====================== EXTENSIONES v2: batería, cloud, IA, vault, ADB, media, widgets, temas ======================
import calendar, ctypes, hmac

EXT_FILE = BASE / "ext_state.json"
THEMES = {
    "cyber": {"name": "Cyberpunk Neón", "vars": {"--cy": "#00F0FF", "--mg": "#FF007F", "--dim": "#0b3b42", "--txt": "#bdf8ff",
              "--mut": "#6fbcc6", "--cyr": "0,240,255", "--mgr": "255,0,127", "--bg": "#000000", "--pn": "#03181b"}},
    "matrix": {"name": "Matrix Verde", "vars": {"--cy": "#00FF66", "--mg": "#B6FF3C", "--dim": "#0a3d1c", "--txt": "#c9ffd9",
               "--mut": "#5fbf82", "--cyr": "0,255,102", "--mgr": "182,255,60", "--bg": "#000000", "--pn": "#031a0c"}},
    "synth": {"name": "Synthwave Ámbar", "vars": {"--cy": "#FFB000", "--mg": "#FF3CAC", "--dim": "#4a2f00", "--txt": "#ffe9c2",
              "--mut": "#c99a4b", "--cyr": "255,176,0", "--mgr": "255,60,172", "--bg": "#07020f", "--pn": "#1a0c1f"}},
}
DEVS = ("iphone", "quest2", "ipad")
DEF_RATE = {"iphone": 1.0, "ipad": 0.6, "quest2": 0.8}      # % por minuto al cargar (si aún no hay muestras)
STATE.update({"theme": "cyber", "themes": THEMES, "proj": {}, "media": None, "games": [], "anime": [], "radar": None,
              "habits": [], "vault": {"open": False, "left": 0}, "blackout": False,
              "devices": {d: {"level": None, "charging": False, "ttf_min": None, "ttf_txt": "—", "updated": 0} for d in DEVS}})
AI = {"reset": 0, "gemini": "ONLINE", "g_t": 0}
CLAUDE_CD = int(float(CFG.get("CLAUDE_COOLDOWN_H", 5)) * 3600)
VAULT = {"until": 0}
ADB = {"connected": False, "awake": None, "sleeping": False, "blackout": False, "native": False, "err": ""}
HUD = {"seen": 0.0, "reopen": 0.0, "url": ""}
BATT = {}


def _bool(v):
    return str(v).strip().lower() in ("1", "true", "yes", "on", "si", "sí", "charging")


def ext_save():
    if STATE["demo"]:
        return
    try:
        EXT_FILE.write_text(json.dumps({"theme": STATE["theme"], "claude_reset": AI["reset"], "habits": [
            {k: h[k] for k in ("id", "text", "streak", "best", "last")} for h in STATE["habits"]]}, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log("ext_save:", e)


def ext_load():
    try:
        d = json.loads(EXT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    if d.get("theme") in THEMES:
        STATE["theme"] = d["theme"]
    STATE["habits"], AI["reset"] = d.get("habits", []), d.get("claude_reset", 0)


# ------------------------------ Batería + Time to Full ------------------------------
def _hm(m):
    return "FULL" if m == 0 else (f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min")


def battery_update(dev, level, charging):
    key = re.sub(r"[^a-z0-9]", "", str(dev).lower())
    dev = next((d for d in DEVS if key.startswith(d[:4])), None)
    if not dev:
        raise ValueError("device debe ser iphone, quest2 o ipad")
    level, now = max(0.0, min(100.0, float(level))), time.time()
    prev = STATE["devices"][dev]["level"]
    h = BATT.setdefault(dev, [])
    if h and h[-1][2] != charging:
        h.clear()                                  # cambió carga/descarga: se reinicia la pendiente
    h.append((now, level, charging))
    del h[:-12]
    rate = None
    if charging and len(h) >= 2:
        dt, dl = (h[-1][0] - h[0][0]) / 60, h[-1][1] - h[0][1]
        if dt >= 2 and dl > 0:
            rate = dl / dt                         # %/min medido
    rate = rate or DEF_RATE[dev]
    ttf = (0 if level >= 100 else max(1, round((100 - level) / rate))) if charging else None
    with LOCK:
        STATE["devices"][dev] = {"level": level, "charging": charging, "ttf_min": ttf, "ttf_txt": _hm(ttf) if ttf is not None else "—",
                                 "rate": round(rate, 2), "measured": rate != DEF_RATE[dev], "updated": now}
    log(f"Batería {DN[dev]}: {level:.0f}% {'cargando' if charging else 'en batería'}")
    if charging and level >= 100 and (prev is None or prev < 100):
        toast(f"{DN[dev]} AL 100%", "Carga completa")
    elif not charging and level <= 20 and (prev is None or prev > 20):
        toast(f"{DN[dev]} {level:.0f}%", "Batería baja")


# ------------------------------ Cloud / IA / Vault ------------------------------
def cloud_status():
    out = []
    for k, label in (("icloud", "iCloud"), ("gdrive", "Google Drive")):
        c = (CFG.get("CLOUD") or {}).get(k) or {}                 # config.json: "CLOUD": {"icloud": {"used_gb": 38, "total_gb": 50}}
        used, tot = float(c.get("used_gb", 0)), float(c.get("total_gb", 0))
        out.append({"id": k, "name": label, "used_gb": used, "total_gb": tot, "pct": round(used / tot * 100) if tot else None, "manual": True})
    try:
        u = shutil.disk_usage(CFG.get("SSD_PATH") or (BASE.anchor or "/"))
        out.append({"id": "ssd", "name": "SSD local", "used_gb": round(u.used / 2**30, 1), "total_gb": round(u.total / 2**30, 1),
                    "pct": round(u.used / u.total * 100), "manual": False})
    except Exception as e:
        log("cloud ssd:", e)
    return {"items": out, "ts": time.time()}


def _gemini_ping():
    AI["g_t"] = time.time()
    try:
        request.urlopen("https://generativelanguage.googleapis.com/", timeout=4)
        AI["gemini"] = "ONLINE"
    except error.HTTPError:
        AI["gemini"] = "ONLINE"                    # respondió algo = es alcanzable
    except Exception:
        AI["gemini"] = "OFFLINE"


def ai_status(act=None):
    if act == "limit":
        AI["reset"] = time.time() + CLAUDE_CD       # empieza el cooldown de 5 h
        ext_save()
    elif act == "reset":
        AI["reset"] = 0
        ext_save()
    if not STATE["demo"] and time.time() - AI["g_t"] > 60:
        threading.Thread(target=_gemini_ping, daemon=True).start()
    left = max(0, AI["reset"] - time.time())
    return {"gemini": AI["gemini"], "claude": {"limited": left > 0, "left_s": int(left), "reset_at": AI["reset"] or None,
            "reset_txt": tz_dt(AI["reset"]).strftime("%H:%M") if left > 0 else None, "cooldown_s": CLAUDE_CD}}


def vault_open():
    return time.time() < VAULT["until"]


def vault_auth(on, pin=""):
    if not on:
        VAULT["until"] = 0
        return {"ok": True, "authorized": False}
    want = str(CFG.get("VAULT_PIN", ""))
    if want and not hmac.compare_digest(str(pin), want):
        log("vault: PIN incorrecto")
        time.sleep(1)                               # frena fuerza bruta
        return {"ok": False, "authorized": False, "need_pin": True}
    VAULT["until"] = time.time() + int(CFG.get("VAULT_TTL", 300))
    return {"ok": True, "authorized": True, "left_s": int(CFG.get("VAULT_TTL", 300))}


# ------------------------------ ADB robusto ------------------------------
def adb_sync(*args, timeout=10):
    if STATE["demo"]:
        return True, "device"
    if not ADB_ON:
        return False, "ADB desactivado (--no-adb)"
    try:
        r = subprocess.run([adb_bin(), "-s", CFG["PROJECTOR"], *args], capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except Exception as e:
        return False, str(e)


def adb_probe():
    ok, out = adb_sync("get-state", timeout=5)
    ADB["connected"] = ok and out.strip() == "device"
    if ADB["connected"]:
        ok2, p = adb_sync("shell", "dumpsys power | grep -m1 mWakefulness=", timeout=6)
        if ok2 and "mWakefulness=" in p:
            ADB["awake"] = "Awake" in p
        ADB["err"] = ""
    else:
        ADB["awake"], ADB["err"] = None, out[:80]
    return ADB["connected"]


def adb_reconnect():
    if ADB_ON and not STATE["demo"]:
        try:
            subprocess.run([adb_bin(), "disconnect", CFG["PROJECTOR"]], capture_output=True, timeout=8, creationflags=NOWIN)
            r = subprocess.run([adb_bin(), "connect", CFG["PROJECTOR"]], capture_output=True, text=True, timeout=12, creationflags=NOWIN)
            log("adb reconnect:", (r.stdout + r.stderr).strip())
        except Exception as e:
            log("adb reconnect error:", e)
    return adb_probe()


def proj_wake():
    ADB.update(blackout=False, sleeping=False, native=False)
    STATE["blackout"] = False
    if not adb_probe():
        adb_reconnect()
    adb_sync("shell", "input", "keyevent", "224")      # WAKEUP
    time.sleep(1.5)
    adb_sync("shell", "input", "keyevent", "82")       # MENU: quita pantalla de bloqueo simple
    HUD["reopen"] = time.time()
    open_hud(HUD["url"])
    ADB["awake"] = True


def proj_sleep():
    ADB["sleeping"] = True
    adb_sync("shell", "input", "keyevent", "223")      # SLEEP
    ADB["awake"] = False
    adb_probe()


def proj_blackout():
    ADB.update(blackout=True, sleeping=True)
    STATE["blackout"] = True                           # el HUD se pone negro al instante aunque el ADB tarde
    adb_sync("shell", "input", "keyevent", "3")        # HOME (saca el navegador)
    adb_sync("shell", "input", "keyevent", "223")
    ADB["awake"] = False
    adb_probe()


def proj_hud():
    ADB["native"] = False
    HUD["reopen"] = time.time()
    open_hud(HUD["url"])


def adb_watchdog():
    fails = 0
    while True:
        try:
            if adb_probe():
                fails, now = 0, time.time()
                if ADB["sleeping"] and ADB["awake"] and not ADB["blackout"]:
                    ADB["sleeping"] = False                 # alguien lo despertó a mano
                if ADB["awake"] and not ADB["sleeping"] and not ADB["blackout"] and not ADB["native"] and now - HUD["seen"] > 25 and now - HUD["reopen"] > 30:
                    HUD["reopen"] = now
                    log("watchdog: el HUD no da señal -> reabriendo")
                    open_hud(HUD["url"])
                time.sleep(10)
            else:
                fails += 1
                log(f"watchdog: ADB caído ({ADB['err']}) intento {fails}")
                adb_reconnect()
                time.sleep(min(60, 5 * fails))
        except Exception as e:
            log("watchdog:", e)
            time.sleep(10)


PROJ_ACTS = {"proj_wake": proj_wake, "proj_sleep": proj_sleep, "proj_reconnect": adb_reconnect, "proj_hud": proj_hud}


# ------------------------------ Multimedia real (SMTC) ------------------------------
MK = {"play": 0xB3, "pause": 0xB3, "toggle": 0xB3, "next": 0xB0, "prev": 0xB1}   # teclas multimedia de Windows
DEMO_M = {"playing": True, "t": time.time()}


async def _smtc_full():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    s = (await M.request_async()).get_current_session()
    if not s:
        return None
    p = await s.try_get_media_properties_async()
    if not p.title:
        return None
    out = {"title": p.title, "artist": p.artist or "", "album": p.album_title or "", "app": s.source_app_user_model_id or "",
           "playing": int(s.get_playback_info().playback_status) == 4}
    try:
        tl = s.get_timeline_properties()
        out.update(dur=(tl.end_time - tl.start_time).total_seconds(), pos=tl.position.total_seconds(), pos_ts=tl.last_updated_time.timestamp())
    except Exception:
        pass
    key = f"{p.title}|{p.artist}"
    if key != COVER["key"]:
        COVER.update(key=key, bytes=b"", v=COVER["v"] + 1)
        try:
            await _read_thumb(p.thumbnail)
        except Exception:
            pass
    if COVER["bytes"]:
        out["cover"] = f"/cover?v={COVER['v']}"
    return out


async def _smtc_ctl(act):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    s = (await M.request_async()).get_current_session()
    if not s:
        return False
    f = {"play": s.try_play_async, "pause": s.try_pause_async, "toggle": s.try_toggle_play_pause_async,
         "next": s.try_skip_next_async, "prev": s.try_skip_previous_async}[act]
    return bool(await f())


def media_ctl(act):
    if act not in MK:
        return
    if STATE["demo"]:
        DEMO_M["playing"] = {"play": True, "pause": False}.get(act, not DEMO_M["playing"])
        return
    if os.name != "nt":
        return log("media: solo Windows")
    try:
        if asyncio.run(_smtc_ctl(act)):
            return
    except Exception as e:
        warn_once("smtc_ctl", f"SMTC no disponible ({e}); uso teclas multimedia")
    m = STATE.get("media")
    if m and ((act == "play" and m["playing"]) or (act == "pause" and not m["playing"])):
        return
    u = ctypes.windll.user32
    u.keybd_event(MK[act], 0, 0, 0)
    u.keybd_event(MK[act], 0, 2, 0)


def media_loop(demo):
    while True:
        m = None
        try:
            if demo:
                m = {"title": "Nightcall", "artist": "Kavinsky", "album": "OutRun", "app": "demo", "playing": DEMO_M["playing"],
                     "dur": 258, "pos": (time.time() - DEMO_M["t"]) % 258, "pos_ts": time.time()}
            elif os.name == "nt":
                m = asyncio.run(_smtc_full())
        except ImportError:
            warn_once("media_imp", "Media remota: pip install winrt-runtime winrt-Windows.Media.Control winrt-Windows.Foundation winrt-Windows.Foundation.Collections")
        except Exception as e:
            warn_once("media_err", f"media: {e}")
        with LOCK:
            STATE["media"] = m
        time.sleep(2)


# ------------------------------ Widgets: juegos gratis, anime, radar ------------------------------
def _jget(url, body=None, timeout=12):
    req = request.Request(url, data=json.dumps(body).encode() if body else None, headers={
        "User-Agent": "Mozilla/5.0 cyberhud", "Accept": "application/json", "Content-Type": "application/json"})
    with request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_games():
    cc = CFG.get("COUNTRY", "PE")
    j = _jget(f"https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=es-ES&country={cc}&allowCountries={cc}")
    out = []
    for e in j["data"]["Catalog"]["searchStore"]["elements"]:
        po = ((e.get("promotions") or {}).get("promotionalOffers") or [])
        if not po or not po[0].get("promotionalOffers") or e["price"]["totalPrice"]["discountPrice"] != 0:
            continue
        end = po[0]["promotionalOffers"][0]["endDate"]
        imgs = {i["type"]: i["url"] for i in e.get("keyImages", [])}
        img = next((imgs[t] for t in ("OfferImageWide", "DieselStoreFrontWide", "Thumbnail") if t in imgs), next(iter(imgs.values()), ""))
        out.append({"title": e["title"], "img": img, "end_ts": calendar.timegm(time.strptime(end[:19], "%Y-%m-%dT%H:%M:%S"))})
    return out


def fetch_anime():
    user = CFG.get("ANILIST_USER")
    if not user:
        warn_once("anilist", "Anime Tracker: agrega tu usuario de AniList (abre «Configuración» desde el icono de CyberHUD (bandeja))")
        return []
    q = ("query($u:String){MediaListCollection(userName:$u,type:ANIME,status:CURRENT){lists{entries{progress media{"
         "title{romaji english}episodes nextAiringEpisode{episode timeUntilAiring}}}}}}")
    j = _jget("https://graphql.anilist.co", {"query": q, "variables": {"u": user}})
    out, now = [], time.time()
    for L in j["data"]["MediaListCollection"]["lists"]:
        for e in L["entries"]:
            m, n = e["media"], e["media"].get("nextAiringEpisode") or {}
            out.append({"title": m["title"]["english"] or m["title"]["romaji"], "ep": e["progress"], "total": m.get("episodes"),
                        "next_ep": n.get("episode"), "at": now + n["timeUntilAiring"] if n else None,
                        "behind": max(0, n["episode"] - 1 - e["progress"]) if n else 0})
    out.sort(key=lambda a: a["at"] or 9e12)
    return out[:6]


def fetch_radar():
    cc = CFG.get("MUSIC_COUNTRY", "pe")
    for c in (cc, "us"):
        for feed, kind in (("new-releases", "albums"), ("coming-soon", "albums"), ("hot-tracks", "songs"), ("most-played", "albums")):
            try:
                r = _jget(f"https://rss.applemarketingtools.com/api/v2/{c}/music/{feed}/10/{kind}.json")["feed"]["results"]
            except Exception:
                continue
            if r:
                return {"feed": feed, "items": [{"name": x["name"], "artist": x["artistName"], "art": x.get("artworkUrl100", "")} for x in r]}
    raise RuntimeError("Apple RSS no respondió")


def feeds_loop():
    jobs = [("games", fetch_games, 3600), ("anime", fetch_anime, 900), ("radar", fetch_radar, 3600)]
    nxt = {k: 0 for k, _, _ in jobs}
    while True:
        for k, fn, every in jobs:
            if time.time() >= nxt[k]:
                try:
                    v = fn()
                    with LOCK:
                        STATE[k] = v
                    nxt[k] = time.time() + every
                except Exception as e:
                    log(f"{k}: {e}")
                    nxt[k] = time.time() + 300
        time.sleep(20)


# ------------------------------ Cine (YouTube), luz ambiental, avisos y mando ADB ------------------------------
DN = {"iphone": "iPhone", "quest2": "Quest 2", "ipad": "iPad"}
KEYS = {"up": 19, "down": 20, "left": 21, "right": 22, "ok": 23, "back": 4, "home": 3, "vol_up": 24, "vol_down": 25, "mute": 164}
LIGHT, CINE, TOASTN = {"auto": None, "scene": None}, {"n": 0}, {"n": 0}
STATE.update({"cinema": {"id": "", "list": "", "title": "", "channel": "", "cmd": "", "n": 0}, "light": {"pct": 100, "label": "AMBIENTAL"},
              "toast": None, "cine_presets": CFG.get("CINEMA_PRESETS") or [{"title": "Lofi Girl · 24/7", "url": "jfKfPfyJRdk"}]})


def toast(title, msg):
    TOASTN["n"] += 1
    STATE["toast"] = {"id": TOASTN["n"], "title": title, "msg": msg}


def light_set(pct):
    pct = max(0, min(100, int(float(pct))))
    STATE["light"] = {"pct": pct, "label": "MODO CINE" if pct <= 20 else "AMBIENTAL"}
    url = CFG.get("LIGHT_WEBHOOK")                  # ej. http://homeassistant.local:8123/api/webhook/luz?pct={pct}
    if url and not STATE["demo"]:
        def go():
            try:
                request.urlopen(url.replace("{pct}", str(pct)), timeout=5).read()
            except Exception as e:
                log("light webhook:", e)
        threading.Thread(target=go, daemon=True).start()


def yt_parse(s):
    s = str(s).strip()
    v = re.search(r"(?:v=|youtu\.be/|embed/|shorts/|live/)([A-Za-z0-9_-]{11})", s) or re.fullmatch(r"([A-Za-z0-9_-]{11})", s)
    l = re.search(r"[?&]list=([A-Za-z0-9_-]+)", s)
    return (v.group(1) if v else ""), (l.group(1) if l else "")


def _yt_title(vid):
    try:
        j = _jget("https://www.youtube.com/oembed?format=json&url=" + parse.quote(f"https://www.youtube.com/watch?v={vid}"), timeout=6)
        with LOCK:
            if STATE["cinema"]["id"] == vid:
                STATE["cinema"].update(title=j.get("title", ""), channel=j.get("author_name", ""))
    except Exception as e:
        log("oembed:", e)


def cinema_play(url, title=""):
    vid, lst = yt_parse(url)
    if not (vid or lst):
        return log("cine: enlace de YouTube no válido")
    ADB["native"] = False
    STATE["cinema"] = {"id": vid, "list": lst, "title": title or ("Lista de reproducción" if not vid else "Cargando…"), "channel": "", "cmd": "", "n": CINE["n"]}
    scene_set("cinema")
    if vid and not title:
        threading.Thread(target=_yt_title, args=(vid,), daemon=True).start()


def cinema_ctl(act):
    if act in ("play", "pause", "mute", "unmute", "vol_up", "vol_down"):
        CINE["n"] += 1
        STATE["cinema"].update(cmd=act, n=CINE["n"])      # el dashboard lo ejecuta sobre el iframe


def cinema_native():
    c = STATE["cinema"]
    if c["id"] or c["list"]:
        ADB["native"] = True                              # el watchdog no reabre el HUD mientras tanto
        adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d",
            f"https://www.youtube.com/watch?v={c['id']}" if c["id"] else f"https://www.youtube.com/playlist?list={c['list']}")


def ext_cmd2(k, c):
    if k == "cinema_play":
        cinema_play(c.get("url", ""), str(c.get("title", ""))[:90])
    elif k == "cinema_ctl":
        cinema_ctl(str(c.get("action", "")))
    elif k == "cinema_native":
        cinema_native()
    elif k == "key" and c.get("code") in KEYS:
        adb("shell", "input", "keyevent", str(KEYS[c["code"]]))
    elif k == "light":
        light_set(c.get("pct", 100))                      # manual: manda hasta el próximo cambio de escena
    elif k == "toast":
        toast(str(c.get("title", "AVISO"))[:40], str(c.get("msg", ""))[:90])
    else:
        return False
    return True


def ext_tick():
    sc = STATE["scene"]
    want = 15 if (sc == "cinema" and STATE["mode"] == "idle") else 100
    if want != LIGHT["auto"]:
        LIGHT["auto"] = want
        light_set(want)
    if sc != LIGHT["scene"]:
        if LIGHT["scene"] is not None and ADB["native"]:
            ADB["native"] = False                         # elegiste otra escena: vuelve el HUD
            open_hud(HUD["url"])
        LIGHT["scene"] = sc


# ------------------------------ Comandos, bucle de estado y API HTTP ------------------------------
def ext_cmd(c):
    k = c.get("cmd", "")
    if k == "theme" and c.get("name") in THEMES:
        STATE["theme"] = c["name"]
        ext_save()
    elif k == "media":
        media_ctl(str(c.get("action", "")))
    elif ext_cmd2(k, c):
        pass
    elif k in PROJ_ACTS:
        threading.Thread(target=PROJ_ACTS[k], daemon=True).start()
    elif k == "panic":
        if vault_open():
            STATE["blackout"] = True
            threading.Thread(target=proj_blackout, daemon=True).start()
        else:
            log("panic rechazado: la Sala Secreta está cerrada")
    elif k == "habit_add" and str(c.get("text", "")).strip() and len(STATE["habits"]) < 8:
        H = STATE["habits"]
        H.append({"id": max([h["id"] for h in H] + [0]) + 1, "text": str(c["text"]).strip()[:40], "streak": 0, "best": 0, "last": ""})
        ext_save()
    elif k == "habit_check":
        day = lambda i: tz_dt(time.time() - 86400 * i).strftime("%Y-%m-%d")
        for h in STATE["habits"]:
            if h["id"] == c.get("id") and h["last"] != day(0):
                h["streak"] = h["streak"] + 1 if h["last"] == day(1) else 1
                h["best"], h["last"] = max(h["best"], h["streak"]), day(0)
        ext_save()
    elif k == "habit_del":
        STATE["habits"] = [h for h in STATE["habits"] if h["id"] != c.get("id")]
        ext_save()


def ext_loop():
    while True:
        ext_tick()
        day = lambda i: tz_dt(time.time() - 86400 * i).strftime("%Y-%m-%d")
        with LOCK:
            for h in STATE["habits"]:
                h["today"], h["live"] = h["last"] == day(0), (h["streak"] if h["last"] in (day(0), day(1)) else 0)
            STATE["vault"] = {"open": vault_open(), "left": max(0, int(VAULT["until"] - time.time()))}
            STATE["proj"] = {"target": CFG["PROJECTOR"], "adb_on": ADB_ON or STATE["demo"], **{k: ADB[k] for k in ("connected", "awake", "sleeping", "blackout", "native", "err")},
                             "hud_ago": int(time.time() - HUD["seen"]) if HUD["seen"] else None}
        time.sleep(1)


def _params(h, method):
    d = {k: v[0] for k, v in parse.parse_qs(parse.urlsplit(h.path).query).items()}
    if method == "POST":
        raw = h.rfile.read(min(int(h.headers.get("Content-Length", 0)), 4096))
        try:
            b = json.loads(raw or b"{}")
        except Exception:
            b = {k: v[0] for k, v in parse.parse_qs(raw.decode("utf-8", "ignore")).items()}
        d.update(b if isinstance(b, dict) else {})
    return d


def ext_api(h, method, path):
    def rep(o, code=200):
        b = json.dumps(o, ensure_ascii=False).encode("utf-8")
        h.send_response(code)
        for k, v in (("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"), ("Content-Length", str(len(b)))):
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(b)
    try:
        P = _params(h, method)
        if path == "/api/battery":                       # GET o POST: device, level, charging
            if "device" in P and "level" in P:
                battery_update(P["device"], P["level"], _bool(P.get("charging", False)))
                if "free_gb" in P:
                    storage_update(P["device"], P["free_gb"], P.get("total_gb"))
            return rep({"ok": True, "devices": STATE["devices"]})
        if path == "/api/storage":                       # GET o POST: device, free_gb, total_gb
            if "device" in P and "free_gb" in P:
                storage_update(P["device"], P["free_gb"], P.get("total_gb"))
            return rep({"ok": True, "storage": STORAGE})
        if path == "/api/cloud":
            return rep(cloud_status())
        if path == "/api/ai-status":                     # claude=limit inicia el cooldown; claude=reset lo borra
            return rep(ai_status(P.get("claude") or ("limit" if _bool(P.get("claude_limit")) else None)))
        if path == "/api/vault-auth":
            if method == "GET":
                return rep({"authorized": vault_open(), "pin_required": bool(CFG.get("VAULT_PIN"))})
            return rep(vault_auth(_bool(P.get("authorized", True)), P.get("pin", "")))
    except ValueError as e:
        return rep({"ok": False, "error": str(e)}, 400)
    except Exception as e:
        log("api error:", e)
        return rep({"ok": False}, 500)
    h.send_error(404)


def ext_boot(demo, url):
    HUD.update(url=url, seen=time.time(), reopen=time.time())
    if "cinema" not in STATE["scenes"]:
        STATE["scenes"].append("cinema")
    if demo:
        STATE["cinema"] = {"id": "jfKfPfyJRdk", "list": "", "title": "Lofi Beats · 24/7 Radio", "channel": "Lofi Girl", "cmd": "", "n": 0}
    if demo:
        now = time.time()
        STATE["devices"].update({"iphone": {"level": 72, "charging": True, "ttf_min": 28, "ttf_txt": "28 min", "updated": now},
                                 "quest2": {"level": 41, "charging": False, "ttf_min": None, "ttf_txt": "—", "updated": now},
                                 "ipad": {"level": 88, "charging": True, "ttf_min": 20, "ttf_txt": "20 min", "updated": now}})
        STATE["games"] = [{"title": "Juego Demo Neón", "img": "", "end_ts": now + 86400 * 2}, {"title": "Cyber Frontier", "img": "", "end_ts": now + 86400 * 2}]
        STATE["anime"] = [{"title": "Cyberpunk: Edgerunners", "ep": 4, "total": 10, "next_ep": 6, "at": now + 90000, "behind": 1},
                          {"title": "Ghost in the Shell", "ep": 7, "total": 12, "next_ep": 8, "at": now + 200000, "behind": 0}]
        STATE["radar"] = {"feed": "new-releases", "items": [{"name": "Neon Skies", "artist": "The Midnight", "art": ""},
                                                           {"name": "Nightdrive", "artist": "Kavinsky", "art": ""}, {"name": "Turbo", "artist": "Carpenter Brut", "art": ""}]}
        STATE["habits"] = [{"id": 1, "text": "Leer 20 min", "streak": 5, "best": 9, "last": tz_dt().strftime("%Y-%m-%d")}, {"id": 2, "text": "Entrenar", "streak": 2, "best": 4, "last": ""}]
        ADB.update(connected=True, awake=True)
    else:
        ext_load()
    fns = [ext_loop, lambda: media_loop(demo)] + ([] if demo else [feeds_loop]) + ([adb_watchdog] if ADB_ON and not demo else [])
    for fn in fns:
        threading.Thread(target=fn, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, cache="no-store"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = parse.unquote(self.path.split("?")[0])
        if path == "/state.json":
            if "h=1" in self.path:
                HUD["seen"] = time.time()   # el dashboard de la pared está vivo
            with LOCK:
                STATE["server_time"] = time.time()
                STATE["tz_offset"] = int(tz_dt().utcoffset().total_seconds())
                body = json.dumps(STATE).encode("utf-8")
            return self._send(body, "application/json")
        if path in ("/", "/index.html", "/dashboard.html"):
            f = RES / "dashboard.html"
            if f.exists():
                return self._send(f.read_bytes(), "text/html; charset=utf-8")
            return self.send_error(404, "Falta dashboard.html junto al script")
        if path == "/remote":
            f = RES / "remote.html"
            return self._send(f.read_bytes(), "text/html; charset=utf-8") if f.exists() else self.send_error(404, "Falta remote.html junto al script")
        if path.startswith("/api/"):
            if api_denied(self):
                return
            return ext_api(self, "GET", path)
        if path == "/control":
            return self._send(CONTROL_HTML.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/cover" and COVER["bytes"]:
            return self._send(COVER["bytes"], COVER["mime"], "max-age=600")
        if path.startswith("/art/"):
            f = ART_DIR / Path(path[5:]).name
            if f.suffix.lower() in ART_EXT and f.is_file():
                return self._send(f.read_bytes(), ART_EXT[f.suffix.lower()], "max-age=3600")
        self.send_error(404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path.startswith("/api/") and api_denied(self):
            return
        if path != "/api/cmd":
            return ext_api(self, "POST", path) if path.startswith("/api/") else self.send_error(404)
        try:
            n = min(int(self.headers.get("Content-Length", 0)), 2048)
            handle_cmd(json.loads(self.rfile.read(n) or b"{}"))
        except Exception as e:
            log("cmd error:", e)
        self._send(b"{}", "application/json")


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((str(CFG.get("PROJECTOR", "")).split(":")[0] or "8.8.8.8", 80))  # solo elige la interfaz de red; no envía datos
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------------------------- Main ----------------------------------
def main():
    global ADB_ON
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--no-adb", action="store_true")
    args = ap.parse_args()
    ADB_ON = not args.no_adb and bool(CFG.get("ADB_ENABLED", True))

    if args.dump:
        d = poll_live()
        print(json.dumps(d, indent=2, ensure_ascii=False) if d else "Sin partida activa (API 2999 no responde).")
        return

    STATE["demo"] = args.demo
    boot_modules(args.demo)
    extra_boot(args.demo)
    hub_boot(args.demo)
    srv = ThreadingHTTPServer(("0.0.0.0", CFG["PORT"]), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://{lan_ip()}:{CFG['PORT']}/"
    log("HUD disponible en", url, "| Control:", url + "control", "| Panel móvil:", url + "remote")

    adb_connect()
    open_hud(url)
    ext_boot(args.demo, url)

    threading.Thread(target=sys_loop, args=(args.demo,), daemon=True).start()
    threading.Thread(target=activity_loop, args=(args.demo,), daemon=True).start()
    threading.Thread(target=view_loop, daemon=True).start()
    threading.Thread(target=hotkey_loop, daemon=True).start()
    for fn in (pomo_loop, scene_loop, art_loop, rem_loop) + (() if args.demo else (weather_loop,)):
        threading.Thread(target=fn, daemon=True).start()
    if args.demo:
        STATE["rank"] = {"tier": "EMERALD", "rank": "III", "lp": 62, "wins": 41, "losses": 37}
        STATE["lp_stats"] = {"avg_win": 22.5, "avg_loss": -17.0, "n_win": 8, "n_loss": 6,
                             "trend": [{"v": v, "r": r, "lp": v % 100} for v, r in zip(
                                 [1380, 1402, 1385, 1410, 1432, 1415, 1440, 1462], [None, "W", "L", "W", "W", "L", "W", "W"])]}
        nm = ["Jugador", "a2", "a3", "a4", "a5", "Rival", "e2", "e3", "e4", "e5"]
        STATE["players_info"] = {f"{n}#lan": {"tier": "GOLD", "div": "II", "lp": 40 + i * 7, "wr": 48 + i, "games": 120,
                                              "top": [{"champ": c, "name": c, "pts": 90000} for c in ("Ahri", "Zed", "Lux")]}
                                 for i, n in enumerate(nm)}
    else:
        threading.Thread(target=refresh_rank, daemon=True).start()
    next_rank = time.time() + CFG["RANK_REFRESH_SECS"]
    misses, t0 = 0, time.time()

    while True:
        try:
            data = fake_live(time.time() - t0) if args.demo else poll_live()
            game = parse_game(data) if data else None
            if game:
                misses = 0
                with LOCK:
                    started = STATE["mode"] != "ingame"
                    STATE["mode"], STATE["game"] = "ingame", game
                LAST["g"] = game
                if started:
                    use_account(game.get("riot_id"))
                    game_started(game)
                    log(f"Partida detectada: {game['me']['champName']} vs "
                        f"{game['lane']['champName'] if game['lane'] else '?'}")
                    open_hud(url)  # trae el HUD al frente por si el proyector cambió de app
            else:
                misses += 1
                with LOCK:
                    was = STATE["mode"] == "ingame"
                if was and misses >= CFG["END_MISSES"]:
                    with LOCK:
                        STATE["mode"], STATE["game"] = "idle", None
                    log("Partida terminada -> resumen 45 s y reposo")
                    game_ended()
                    open_hud(url)
                    next_rank = time.time() + 25  # el LP tarda unos segundos en actualizarse
            if time.time() >= next_rank:
                next_rank = time.time() + CFG["RANK_REFRESH_SECS"]
                threading.Thread(target=refresh_rank, daemon=True).start()
        except Exception as e:
            log("loop error:", e)
        time.sleep(CFG["POLL_SECS"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
