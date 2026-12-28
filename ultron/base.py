"""Rutas, configuración y utilidades comunes."""
import json, os, threading, time, unicodedata
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("TRON_DATOS") or BASE / "datos")
DATA.mkdir(parents=True, exist_ok=True)
WIN = os.name == "nt"
LOCK = threading.RLock()

DEFECTO = {"city": "Lima", "modo": "gratuito", "modelos": {}, "claves": {}, "limite_premium_usd": 1.0,
           "parada": False, "turbo": False, "perfil": "normal", "modulos": {}, "tv": {}, "avisos_voz": True, "reglas_avisos": {}, "silencio": {"activo": False, "desde": "23:00", "hasta": "07:00"},
           "voz": {"modelo": "base", "palabra": True, "interrumpir": True}, "auto_gaming": True}


def load(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except OSError:
        return default
    except ValueError:  # archivo dañado: se aparta, porque el próximo guardado lo borraría
        try:
            (DATA / name).replace(DATA / f"{name}.danado-{int(time.time())}")
        except OSError:
            pass
        return default


def save(name, value):
    with LOCK:
        tmp = DATA / (name + ".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(DATA / name)


def config():
    return {**DEFECTO, **load("config.json", {})}


def set_config(**cambios):
    with LOCK:
        save("config.json", {**config(), **cambios})


def carpeta_trabajo():
    """Única carpeta donde ULTRON puede leer y escribir archivos."""
    if os.environ.get("ULTRON_TRABAJO"):
        p = Path(os.environ["ULTRON_TRABAJO"])
    else:
        p = Path.home() / "Documents" / "ULTRON"
    p.mkdir(parents=True, exist_ok=True)
    return p


def carpeta_modelos():
    """Dónde se instalan la IA local e Image Studio. Se elige en Modelos."""
    return Path(config().get("modelos_en") or Path.home() / "ULTRON")


def plain(text):
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn").strip(" .,!?¿¡")
