"""CyberHUD: la pantalla ambiental del TV Box. ULTRON la sirve, la abre en la tele y guarda sus ajustes; no hace falta el programa original."""
import importlib.util, os, re, shutil, sys, threading, time, webbrowser
from pathlib import Path
from . import bus, tv
from .base import DATA
from .modulos import CARPETA, Modulo, _cap, ajustar, puerto_libre

ESCENAS = {"hud": "Principal", "words": "Reloj de palabras", "music": "Música", "focus": "Enfoque", "art": "Galería", "cinema": "Cine",
           "city": "Ciudad", "ia": "IA local", "dev": "Desarrollo"}
CASA = DATA / "cyberhud"
S, B, N = "texto", "si_no", "numero"
CAMPOS = [  # (grupo, [(clave, etiqueta, tipo)]). «secreto» nunca vuelve a la interfaz, solo si está guardado
    ("League of Legends", [("RIOT_ID", "Riot ID (Nombre#TAG)", S), ("PLATFORM", "Servidor", "servidor"), ("RIOT_API_KEY", "Clave de Riot (rango y LP)", "secreto"),
                           ("ENABLE_GEMINI_COACH", "Coach con Gemini: matchup al empezar y repaso al terminar", B), ("GEMINI_API_KEY", "Clave de Gemini para el coach", "secreto")]),
    ("Ciudad y hora", [("MAP_NAME", "Nombre a mostrar", S), ("LAT", "Latitud", N), ("LON", "Longitud", N), ("TIMEZONE", "Zona horaria", S), ("MAP_ZOOM", "Zoom del mapa (10 a 16)", N),
                       ("CLOCK_12H", "Hora con AM y PM", B), ("MAP_KEY", "Clave del mapa", "secreto")]),
    ("Contenido", [("ANILIST_USER", "Usuario de AniList", S), ("COUNTRY", "País para juegos gratis (2 letras)", S), ("MUSIC_COUNTRY", "País para el radar de música (2 letras)", S),
                   ("GITHUB_USER", "Usuario de GitHub", S), ("GITHUB_TOKEN", "Token de GitHub", "secreto"), ("GH_RELEASES", "Proyectos a seguir, separados por comas", "lista"),
                   ("SCENE_SECS", "Cambiar de escena cada tantos segundos (0: nunca)", N)]),
    ("Servidores y luz", [("MINECRAFT.host", "Servidor de Minecraft", S), ("MINECRAFT.port", "Puerto de Minecraft", N), ("MINECRAFT.name", "Nombre del servidor", S),
                          ("PTERODACTYL.url", "Panel Pterodactyl (URL)", S), ("PTERODACTYL.server_id", "ID del servidor", S), ("PTERODACTYL.api_key", "Clave de Pterodactyl", "secreto"),
                          ("LIGHT_WEBHOOK", "Webhook de tu luz", S)]),
    ("Almacenamiento y seguridad", [("SSD_PATH", "Disco a mostrar", S), ("CLOUD.icloud.used_gb", "iCloud usado (GB)", N), ("CLOUD.icloud.total_gb", "iCloud total (GB)", N),
                                    ("CLOUD.gdrive.used_gb", "Google Drive usado (GB)", N), ("CLOUD.gdrive.total_gb", "Google Drive total (GB)", N),
                                    ("VAULT_PIN", "PIN de la sala secreta", "secreto"), ("REMOTE_TOKEN", "Clave del panel en el celular", "secreto")])]
TIPOS_CAMPO = {k: t for _, cs in CAMPOS for k, _, t in cs}


def comun():
    """cyberhud_common de la v3: ella sabe leer y cifrar su propia configuración."""
    if "cyberhud_common" not in sys.modules:
        e = importlib.util.spec_from_file_location("cyberhud_common", CARPETA / "cyberhud" / "cyberhud_common.py")
        m = importlib.util.module_from_spec(e)
        e.loader.exec_module(m)
        sys.modules["cyberhud_common"] = m
    return sys.modules["cyberhud_common"]


def casa():
    """Carpeta propia. La primera vez copia lo que hubiera en el CyberHUD original, que no se toca."""
    if not CASA.exists():
        vieja = Path(os.environ.get("ULTRON_CYBERHUD_VIEJO") or Path(os.environ.get("APPDATA", "")) / "CyberHUD")
        tmp = CASA.with_name("cyberhud.tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        if vieja.is_absolute() and vieja.is_dir():
            shutil.copytree(vieja, tmp, ignore=shutil.ignore_patterns("logs", "*.lock"))
        tmp.mkdir(exist_ok=True)
        tmp.rename(CASA)
    (CASA / "art").mkdir(exist_ok=True)
    return CASA


def _leer(c, clave):
    for p in clave.split("."):
        c = c.get(p) if isinstance(c, dict) else None
    return c


def ajustes_hud():
    c = comun().load_config(casa())
    return {"servidores": [[p[1], p[0]] for p in comun().PLATFORMS], "arte": len([f for f in (CASA / "art").iterdir() if f.is_file()]), "grupos": [
        {"titulo": g, "campos": [{"id": k, "texto": t, "tipo": tipo, "valor": bool(_leer(c, k)) if tipo in ("secreto", B) else
                                  ", ".join(_leer(c, k) or []) if tipo == "lista" else "" if _leer(c, k) is None else _leer(c, k)} for k, t, tipo in cs]} for g, cs in CAMPOS]}


def guardar_hud(cambios):
    C = comun()
    c = C.load_config(casa())
    for k, v in cambios.items():
        tipo = TIPOS_CAMPO.get(k)
        if tipo is None:
            raise ValueError("Ajuste desconocido.")
        if tipo == "secreto":
            if not v:
                continue  # vacío: se queda como estaba
            v = "" if v == "borrar" else str(v).strip()[:300]
        elif tipo == B:
            v = bool(v)
        elif tipo == N:
            v = str(v).strip().replace(",", ".")
            v = None if v == "" else float(v)
            v = int(v) if v is not None and v == int(v) else v
        elif tipo == "lista":
            v = [x.strip() for x in str(v).split(",") if re.fullmatch(r"\s*[\w.-]+/[\w.-]+\s*", x)][:12]
        elif tipo == "servidor":
            p = next((p for p in C.PLATFORMS if p[1] == v), None)
            if not p:
                raise ValueError("Servidor desconocido.")
            c.update(REGION=p[2], MATCH_REGION=p[3])
        else:
            v = str(v).strip()[:300]
        d, *partes = c, *k.split(".")
        for x in partes[:-1]:
            d[x] = d = dict(d.get(x) or {})
        if v is None:
            d.pop(partes[-1], None)
        else:
            d[partes[-1]] = v
    C.save_config(casa(), c)


class CyberHUD(Modulo):
    bajo_demanda = True  # abrirlo en la tele lo arranca si hace falta
    APP, APK = "com.ultron.cyberhud", CARPETA / "cyberhud" / "tele" / "CyberHUD.apk"
    TELE = {"inicio", "atras", "arriba", "abajo", "izquierda", "derecha", "ok", "subir", "bajar", "silenciar", "encender", "apagar"}

    def __init__(self, *a):
        super().__init__(*a)
        self.puerto, self.tele, self._t = 0, {"conectada": False, "despierta": None}, 0

    def arrancar(self):
        self.puerto = puerto_libre(8741, 8760)
        self.visto = 0
        self.lanzar([sys.executable, "puente.py", "--puerto", str(self.puerto), "--host", "0.0.0.0" if self.permiso("movil") else "127.0.0.1",
                     *os.environ.get("ULTRON_CYBERHUD_ARGS", "").split()],
                    CYBERHUD_HOME=str(casa()), ULTRON_BUS=os.environ.get("ULTRON_URL", "http://127.0.0.1:8717"), ULTRON_MODULO_TOKEN=self.token)

    def estado(self):
        if not self.vivo():
            return "apagado"
        if time.time() - self.visto > 15:
            return "iniciando" if not self.visto else "sin respuesta"
        return "en la tele" if self.datos.get("en_tele") else "conectado"

    def pedir(self, orden, **datos):
        import json, urllib.request
        clave = comun().load_config(casa()).get("REMOTE_TOKEN") or (CASA / "ultron_token.txt").read_text().strip()
        r = urllib.request.Request(f"http://127.0.0.1:{self.puerto}/api/cmd", json.dumps({"cmd": orden, **datos}).encode(), {"X-Token": clave})
        with urllib.request.urlopen(r, timeout=5) as x:
            x.read()

    def _listo(self):
        if not self.vivo():
            self.arrancar()
            ajustar(self.id, activo=True)
        for _ in range(60):
            if self.visto:
                return
            time.sleep(.25)
        raise RuntimeError("CyberHUD no llegó a iniciar. Mira Módulos.")

    # ---- tele ----
    def abrir(self):
        self._listo()
        tv.tunel(self.puerto)
        nueva = not tv.instalada(self.APP)
        if nueva:
            tv.instalar(self.APK)
        al_frente = tv.lanzar_app(self.APP + "/.Pantalla", self.APP)
        for _ in range(40):
            if al_frente and self.datos.get("en_tele"):
                return "CyberHUD está en la tele." + (" También dejé su icono en el inicio del TV Box." if nueva else "")
            time.sleep(.3)
        return "CyberHUD se abrió en la tele, pero todavía no ha cargado." if al_frente else "Pedí abrir CyberHUD, pero todavía no aparece en la tele."

    def cerrar(self):
        return "CyberHUD ya no está en la tele." if tv.quitar_app(self.APP) else "CyberHUD no estaba en la tele."

    def panel(self):
        self._listo()
        webbrowser.open(f"http://127.0.0.1:{self.puerto}/remote")
        return "Abrí el panel de CyberHUD en tu navegador."

    def escena(self, escena):
        self._listo()
        self.pedir("scene", name=escena)
        for _ in range(12):
            if self.datos.get("escena") == escena:
                return f"CyberHUD muestra {ESCENAS[escena]}."
            time.sleep(.3)
        return "La galería está vacía: añade imágenes a su carpeta." if escena == "art" else "Envié el cambio de escena, pero CyberHUD no lo ha confirmado."

    def enfoque(self, accion):
        self._listo()
        self.pedir({"alternar": "pomo_toggle", "saltar": "pomo_skip", "reiniciar": "pomo_reset"}[accion])
        return "Hecho: temporizador de enfoque."

    def meta(self, texto):
        self._listo()
        self.pedir("task_add", text=texto)
        return f"Añadí la meta «{texto[:80]}» a CyberHUD."

    def capacidades(self):
        T = {"type": "string"}
        e = lambda *v: {"type": "string", "enum": list(v)}
        return [_cap("cyberhud_abrir", "Abre CyberHUD en el TV Box (instala su icono la primera vez)", self.abrir),
                _cap("cyberhud_cerrar", "Quita CyberHUD de la tele", self.cerrar),
                _cap("cyberhud_escena", "Cambia la escena de CyberHUD: " + ", ".join(f"{k} ({v})" for k, v in ESCENAS.items()), self.escena, {"escena": e(*ESCENAS)}, ["escena"]),
                _cap("cyberhud_enfoque", "Temporizador de enfoque de CyberHUD", self.enfoque, {"accion": e("alternar", "saltar", "reiniciar")}, ["accion"]),
                _cap("cyberhud_meta", "Añade una meta a CyberHUD", self.meta, {"texto": T}, ["texto"]),
                _cap("cyberhud_panel", "Abre el panel con todas las funciones de CyberHUD en el navegador", self.panel)]

    # ---- lo que manda el puente ----
    def recibir(self, tipo, datos, id):
        if tipo == "estado":
            if set(datos) != {"escena", "escenas", "modo", "en_tele", "enfoque", "tareas"} or datos["escena"] not in ESCENAS or not isinstance(datos["en_tele"], bool):
                raise bus.Rechazado("estado no válido")
            self.datos, self.visto, self.error = datos, time.time(), ""
            from . import auriculares
            return {"tele": self.tele, "auriculares": auriculares.vista()["lista"][:2]}
        accion = datos.get("accion")
        if tipo != "tele" or not (accion in self.TELE | {"hud", "partida"} or accion == "video" and tv.VIDEO.fullmatch(str(datos.get("url")))):
            raise bus.Rechazado("orden no válida")
        if not self.permiso("traer" if accion == "partida" else "tele"):
            return {"hecho": False}
        nombre, args = ("cyberhud_abrir", {}) if accion in ("hud", "partida") else ("tv_video", {"url": datos["url"]}) if accion == "video" else ("tv_control", {"accion": accion})
        from . import cerebro
        threading.Thread(target=cerebro.ejecutar, args=(nombre, args, "panel de CyberHUD"), daemon=True).start()
        return {"hecho": True}

    def vigilar(self):
        """Mantiene el túnel: se pierde cuando el TV Box se reinicia o cambia de red. Si no responde, se insiste cada vez menos."""
        if not self.vivo() or time.time() < self._t:
            return
        try:
            self.tele = {"conectada": True, "despierta": tv.mantener_tunel(self.puerto)}
            self._t = time.time() + 10
        except (RuntimeError, OSError):
            self.tele = {"conectada": False, "despierta": None}
            self._t = time.time() + 60
