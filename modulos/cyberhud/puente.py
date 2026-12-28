"""Adaptador de CyberHUD v3 para ULTRON. lol_hud_bridge.py es la v3 sin cambios: aquí solo se sustituye lo que toca al aparato.
La tele la maneja ULTRON (permisos y registro). Sin teclas simuladas. Por defecto solo escucha en este PC: el TV Box entra por el túnel de ADB."""
import argparse, base64, ctypes, ipaddress, json, os, re, secrets, subprocess, sys, threading, time
from pathlib import Path
from urllib import parse, request
sys.path.append(str(Path(__file__).resolve().parent / "tzdata.zip"))  # Windows no trae las zonas horarias
import lol_hud_bridge as B

AQUI = Path(__file__).resolve().parent
BUS, CLAVE_BUS = os.environ.get("ULTRON_BUS"), os.environ.get("ULTRON_MODULO_TOKEN", "")
VISTO = {"panel": 0.0, "nativo": False, "tele": 0}  # «tele»: la v3 también marca su propio arranque como visto, así que se cuenta aparte
TECLAS = {3: "inicio", 4: "atras", 19: "arriba", 20: "abajo", 21: "izquierda", 22: "derecha", 23: "ok", 24: "subir", 25: "bajar",
          164: "silenciar", 223: "apagar", 224: "encender"}


# ---------- enlace con ULTRON ----------
def bus(tipo, **datos):
    r = request.Request(BUS + "/bus/evento", json.dumps({"tipo": tipo, "datos": datos, "id": secrets.token_hex(8)}).encode(),
                        {"X-Modulo-Token": CLAVE_BUS, "Content-Type": "application/json"})
    with request.urlopen(r, timeout=5) as x:
        return json.load(x)


def tele(accion, **mas):
    def ir():
        try:
            bus("tele", accion=accion, **mas)
        except Exception as e:
            B.log("ULTRON no recibió la orden para la tele:", e)
    if BUS:
        threading.Thread(target=ir, daemon=True).start()


def adb(*a):
    if a[:3] == ("shell", "input", "keyevent") and int(a[3]) in TECLAS:
        tele(TECLAS[int(a[3])])


def adb_sync(*a, timeout=0):
    adb(*a)
    return B.ADB["connected"], ""


def adb_probe():
    return B.ADB["connected"]


def abrir_hud(url):
    """La v3 traía el HUD al frente ella sola. En una tele eso cortaría una película: solo se pide en estos dos casos."""
    if VISTO["nativo"]:
        VISTO["nativo"] = False
        tele("hud")
    elif B.STATE["mode"] == "ingame":
        tele("partida")


def despertar():
    B.ADB.update(blackout=False, sleeping=False, native=False)
    B.STATE["blackout"] = VISTO["nativo"] = False
    tele("hud")  # ULTRON la enciende si hace falta


def mostrar():
    B.ADB["native"] = VISTO["nativo"] = False
    tele("hud")


def cine_nativo():
    c = B.STATE["cinema"]
    if c["id"] or c["list"]:
        B.ADB["native"] = VISTO["nativo"] = True
        tele("video", url="https://www.youtube.com/" + (f"watch?v={c['id']}" if c["id"] else f"playlist?list={c['list']}"))


def radio():
    """El video de ejemplo de la v3 ya no existe: la radio de Lofi Girl estrena dirección en cada emisión y se busca la actual."""
    try:
        q = request.Request("https://www.youtube.com/@LofiGirl/live", headers={"User-Agent": "Mozilla/5.0"})
        with request.urlopen(q, timeout=12) as x:
            m = re.search(r'rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', x.read(3_000_000).decode("utf-8", "replace"))
        B.STATE["cine_presets"] = [{"title": "Lofi Girl", "url": m[1]}] if m else []
    except OSError:
        B.STATE["cine_presets"] = []


def informar():
    while True:
        try:
            r = bus("estado", escena=B.STATE["scene"], escenas=list(B.STATE["scenes"]), modo=B.STATE["mode"],
                    en_tele=time.time() - VISTO["tele"] < 8, enfoque=(B.STATE["focus"] or {}).get("mode", "idle"), tareas=len(B.STATE["tasks"]))
            t = r.get("tele") or {}
            B.STATE["auriculares"] = r.get("auriculares") or []
            B.ADB.update(connected=bool(t.get("conectada")), awake=t.get("despierta"), err="" if t.get("conectada") else "sin conexión")
            if B.ADB["awake"] and B.ADB["sleeping"] and not B.ADB["blackout"]:
                B.ADB["sleeping"] = False
        except Exception as e:
            B.ADB.update(connected=False, awake=None, err="ULTRON no responde")
            B.warn_once("bus", f"ULTRON no responde: {e}")
        time.sleep(2)


# ---------- música: la sesión multimedia de Windows, leída por PowerShell ----------
class Musica:
    """Solo está abierto mientras alguien mira la tele o el panel."""
    def __init__(self):
        self.p, self.sesiones, self.t, self.candado = None, [], 0, threading.Lock()

    def hace_falta(self):
        return time.time() - max(B.HUD["seen"], VISTO["panel"]) < 45

    def cuidar(self):
        while True:
            vivo = self.p is not None and self.p.poll() is None
            if self.hace_falta() and not vivo:
                self.p = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / "musica.ps1")],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
                threading.Thread(target=self.leer, args=(self.p,), daemon=True).start()
            elif vivo and not self.hace_falta():
                self.p.stdin.close()  # el script termina solo
                self.sesiones = []
            time.sleep(3)

    def leer(self, p):
        for linea in p.stdout:
            try:
                d = json.loads(linea.decode("utf-8"))
            except ValueError:
                continue
            if "portada" in d:
                if d["clave"] == B.COVER["key"]:
                    B.COVER.update(bytes=base64.b64decode(d["portada"]), mime=d["tipo"] or "image/jpeg")
            else:
                self.sesiones, self.t = d["sesiones"], time.time()
        self.sesiones = []

    def mandar(self, **d):
        with self.candado:
            if self.p and self.p.poll() is None:
                self.p.stdin.write((json.dumps(d) + "\n").encode())
                self.p.stdin.flush()
                return True
        return False

    def dar(self, s):
        if not s:
            return None
        clave = f"{s['title']}|{s['artist']}"
        if clave != B.COVER["key"]:
            B.COVER.update(key=clave, bytes=b"", v=B.COVER["v"] + 1)
            self.mandar(portada=clave)
        return {**s, **({"cover": f"/cover?v={B.COVER['v']}"} if B.COVER["bytes"] else {})}

    def sonando(self):
        f = B.MUSIC_FILTER
        return self.dar(next((s for s in self.sesiones if s["playing"] and (not f or any(x in s["app"].lower() for x in f))), None))

    async def actual(self):
        sonando = self.sonando()
        s = next((s for s in self.sesiones if s["actual"]), None)
        return sonando if sonando and s and s["title"] == sonando["title"] else s

    def control(self, accion):
        if accion in B.MK and not self.mandar(accion=accion):
            B.log("música: todavía no hay ninguna sesión multimedia")


# ---------- atajos: con Ctrl + Alt, porque F8, F9 y F10 son del Overlay ----------
def atajos():
    if os.name != "nt":
        return
    from ctypes import wintypes
    u, hk = ctypes.windll.user32, B.CFG["HOTKEYS"]
    for i, (k, d) in enumerate((("next", "F9"), ("auto", "F10"), ("pomo", "F8")), 1):
        n = hk.get(k, d)
        if not u.RegisterHotKey(None, i, 0x4003, 0x6F + int(n.upper().lstrip("F"))):
            B.log(f"No pude registrar Ctrl+Alt+{n}")
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            {1: B.hk_next, 2: B.toggle_auto, 3: B.pomo_toggle}[msg.wParam]()


# ---------- web ----------
MANDO = """<style>#toast:not(.on){visibility:hidden}</style><script>
/* mando del TV Box: izquierda y derecha cambian de escena, OK actúa sobre la que se ve */
(()=>{const mandar=(cmd,x={})=>fetch('/api/cmd',{method:'POST',headers:{'X-Token':%s},body:JSON.stringify({cmd,...x})}).then(()=>poll()).catch(()=>{});
window.ultronTecla=t=>{if(!S)return;const ing=S.mode==='ingame',E=S.scenes,i=E.indexOf(S.scene);
if(t==='izquierda'||t==='derecha'){if(ing)mandar('view_set',{name:S.view.cur==='table'?'duel':'table'});else{S.scene=E[(i+(t==='derecha'?1:-1)+E.length)%%E.length];mandar('scene',{name:S.scene})}}
else if(t==='ok'){if(ing)mandar('view_auto');else if(S.scene==='focus')mandar('pomo_toggle');else if(S.scene==='art')mandar('art_next');else if(S.scene==='cinema'){window.__p=!window.__p;mandar('cinema_ctl',{action:window.__p?'pause':'play'})}else mandar('media',{action:'toggle'})}
else if(t==='arriba'||t==='abajo')mandar('pref_set',{key:'bright',value:(S.prefs.bright||100)+(t==='arriba'?10:-10)})};
addEventListener('keydown',e=>{const t={ArrowLeft:'izquierda',ArrowRight:'derecha',ArrowUp:'arriba',ArrowDown:'abajo',Enter:'ok'}[e.key];if(t)ultronTecla(t)})})();
</script>"""


# ---------- estilo de ULTRON ----------
# Un tema más, junto a los de la v3 y elegible en el mando (Estilo). Blanco lo tuyo, rojo los acentos y los rivales. Sus archivos no se tocan.
B.THEMES["ultron"] = {"name": "ULTRON", "vars": {"--cy": "#f6f1f1", "--mg": "#f0202d", "--dim": "#33272a", "--txt": "#e6dcdd", "--mut": "#aa9d9f", "--cyr": "240,32,45", "--mgr": "240,32,45", "--bg": "#040303", "--pn": "#120e0f",
                                                  "--disp": "Saira,'Segoe UI',sans-serif", "--body": "Saira,'Segoe UI',sans-serif", "--barra": "#f0202d", "--ancho": "118%"}}
for _t in B.THEMES.values():  # al cambiar de tema, el siguiente tiene que devolver todo a su sitio
    for _k, _v in {"--disp": "'Orbitron','Segoe UI',sans-serif", "--body": "'Rajdhani','Segoe UI',sans-serif", "--bg": "#000000", "--barra": _t["vars"]["--cy"], "--ancho": "100%"}.items():
        _t["vars"].setdefault(_k, _v)
LETRA = AQUI.parent.parent / "interfaz" / "saira.woff2"
ESTILO = """<style>@font-face{font-family:Saira;src:url(/saira.woff2) format("woff2");font-weight:100 900;font-stretch:50% 125%}
body{font-stretch:92%}#time,#rank .tier,.wt span,#ttl,.md{font-stretch:var(--ancho)}.bar i{background:var(--barra);box-shadow:0 0 1vw var(--barra)}.md.on{background:var(--barra)}</style></head>"""


# La pantalla principal de la v3 puede medir más que la tele y perder el reloj por arriba: se encoge lo justo para que quepa entera
CABER = """<script>{let antes='';const caber=()=>{const a=document.getElementById('app');if(!a)return;if(!a.classList.contains('idle')||a.dataset.scene!=='hud'){a.style.zoom='';antes='';return}
const c=[...a.children].filter(e=>e.offsetHeight&&getComputedStyle(e).position!=='fixed'),k=innerWidth+'x'+innerHeight+c.map(e=>e.offsetHeight);if(!c.length||k===antes)return;
let z=1;a.style.zoom='';for(let i=0;i<7;i++){const r=c.map(e=>e.getBoundingClientRect()),s=getComputedStyle(a),alto=Math.max(...r.map(e=>e.bottom))-Math.min(...r.map(e=>e.top)),hay=innerHeight-(parseFloat(s.paddingTop)+parseFloat(s.paddingBottom))*z,q=hay/alto;
if(q>=1&&(i===0||i>3||q<1.04))break;z=Math.max(.5,Math.min(1,z*(q<1?q*.99:1+(q-1)*.6)));a.style.zoom=z}
antes=innerWidth+'x'+innerHeight+c.map(e=>e.offsetHeight)};setInterval(caber,1000)}</script>"""


def vestir(h):
    # los puntos de la gráfica llevaban los colores escritos a mano; ahora siguen al tema
    h = h.replace("'#00F0FF':t.r==='L'?'#FF007F':'#0b3b42'", "'var(--cy)':t.r==='L'?'var(--mg)':'var(--dim)'").replace('stroke="#0b6b75"', 'stroke="var(--mut)"')
    return h.replace("</head>", ESTILO, 1)


def estrenar():
    """La primera vez deja puesto el tema ULTRON. Después manda lo que se elija en el mando."""
    f = B.BASE / "tema_ultron.txt"
    if not f.exists():
        d = json.loads(B.EXT_FILE.read_text("utf-8")) if B.EXT_FILE.exists() else {}
        f.write_text("tema anterior: " + str(d.get("theme", "cyber")), "utf-8")
        B.EXT_FILE.write_text(json.dumps({**d, "theme": "ultron"}, ensure_ascii=False), "utf-8")
        B.STATE["theme"] = "ultron"


# La v3 no conoce los auriculares: se añade su tarjeta a la flota sin tocar sus archivos
AURICULARES = """<style>.aur{border-left:.3vw solid #e5202b}.aur .nm b{color:#ff4b55;font-size:1.5vw}.aur .bt{display:grid;grid-template-columns:repeat(10,1fr);gap:.25vw;background:none}.aur .bt i{height:.9vw;width:auto;background:#2a1012;box-shadow:none}.aur .bt i.on{background:#e5202b;box-shadow:0 0 .6vw #e5202b}.aur.mal .bt i.on{animation:aurp 1.6s infinite}@keyframes aurp{50%{opacity:.35}}</style><script>
{const base=renderFleet;renderFleet=S=>(S.auriculares||[]).slice(0,1).map(a=>{const n=a.bateria,h=a.leida?new Date(a.leida*1000).toLocaleTimeString('es',{hour:'2-digit',minute:'2-digit'}):'';
return `<div class="ct fd aur${n!=null&&n<=20?' mal':''}"><div class="nm"><span>▸ ${esc(a.nombre)}</span><b>${n==null?'—':n+'%'}</b></div>${n==null?'':`<div class="bt">${Array.from({length:10},(_,i)=>`<i class="${n>i*10?'on':''}"></i>`).join('')}</div>`}<div class="st">${n==null?'receptor conectado · sin dato de batería':`${esc(a.conexion)}${a.carga?' · CARGANDO':''} · leída ${h}`}</div></div>`}).join('')+base(S)}
</script>"""


class Web(B.Handler):
    def local(self):
        return ipaddress.ip_address(self.client_address[0]).is_loopback

    def permitido(self):
        """Una página web cualquiera no puede leer ni mandar aquí: el nombre tiene que ser una dirección IP o localhost."""
        n = parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
        try:
            return n == "localhost" or bool(ipaddress.ip_address(n))
        except ValueError:
            return False

    def do_GET(self):
        if not self.permitido():
            return self.send_error(403)
        ruta = self.path.split("?")[0]
        if ruta == "/state.json":
            if not self.local() and B.api_denied(self):
                return
            if "h=1" in self.path:
                VISTO["tele"] = time.time()
            if "h=1" not in self.path:
                VISTO["panel"] = time.time()
        if ruta in ("/", "/index.html", "/dashboard.html") and self.local():
            h = vestir((AQUI / "dashboard.html").read_text("utf-8")).replace("HY300 PROJECTION SYSTEM", "H96 MAX · ULTRON").replace("Configuración (icono de CyberHUD en la bandeja)", "ULTRON, sección CyberHUD")
            return self._send(h.replace("</body>", AURICULARES + CABER + MANDO % json.dumps(B.CFG["REMOTE_TOKEN"]) + "</body>").encode(), "text/html; charset=utf-8")
        if ruta == "/saira.woff2" and LETRA.is_file():
            return self._send(LETRA.read_bytes(), "font/woff2", "max-age=86400")
        if ruta == "/remote":
            h = vestir((AQUI / "remote.html").read_text("utf-8")).replace("HY300", "H96 MAX").replace("PROYECTOR", "TV BOX")
            h = h.replace("fetch('/state.json',{cache:'no-store'})", "fetch('/state.json',{cache:'no-store',headers:{'X-Token':TKG()}})")
            if self.local():  # en este PC no hace falta escribir la clave
                h = h.replace("<head>", "<head><script>try{localStorage.setItem('tk',%s)}catch(e){}</script>" % json.dumps(B.CFG["REMOTE_TOKEN"]), 1)
            return self._send(h.encode(), "text/html; charset=utf-8")
        super().do_GET()

    def do_POST(self):
        if not self.permitido():
            return self.send_error(403)
        super().do_POST()


def principal():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=8741)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--demo", action="store_true", help="datos y partidas simuladas")
    a = ap.parse_args()
    if not B.CFG.get("REMOTE_TOKEN"):
        f = B.BASE / "ultron_token.txt"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(18))
        B.CFG["REMOTE_TOKEN"] = f.read_text().strip()
    B.CFG.update(PORT=a.puerto, PROJECTOR="TV Box (ULTRON)", ADB_ENABLED=True)
    B.adb, B.adb_sync, B.adb_probe, B.adb_reconnect, B.adb_connect = adb, adb_sync, adb_probe, adb_probe, lambda: None
    B.open_hud, B.proj_wake, B.proj_hud, B.cinema_native = abrir_hud, despertar, mostrar, cine_nativo
    B.PROJ_ACTS.update(proj_wake=despertar, proj_hud=mostrar, proj_reconnect=adb_probe)
    B.adb_watchdog = informar if BUS else (lambda: None)
    B.hotkey_loop = atajos
    try:
        estrenar()
    except (OSError, ValueError) as e:
        B.log("No pude poner el tema ULTRON:", e)
    if not a.demo and not B.CFG.get("CINEMA_PRESETS"):
        threading.Thread(target=radio, daemon=True).start()
    if os.name == "nt" and not a.demo:
        mus = Musica()
        B.now_playing, B._smtc_full, B.media_ctl = mus.sonando, mus.actual, mus.control
        threading.Thread(target=mus.cuidar, daemon=True).start()
    servidor = B.ThreadingHTTPServer
    B.ThreadingHTTPServer = lambda _dir, _h: servidor((a.host, a.puerto), Web)
    if a.demo and BUS:
        threading.Thread(target=informar, daemon=True).start()
    sys.argv = [sys.argv[0]] + (["--demo"] if a.demo else [])
    B.main()


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    try:
        principal()
    except KeyboardInterrupt:
        pass
