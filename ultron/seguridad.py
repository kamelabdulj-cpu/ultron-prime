"""Claves cifradas con la cuenta de Windows (DPAPI) y detección de datos sensibles."""
import base64, ctypes, os, re
from .base import LOCK, WIN, config, set_config

VARIABLES = {"claude": "ANTHROPIC_API_KEY", "groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}


def _dpapi(raw, proteger):
    class Blob(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("p", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(raw, len(raw))
    ent, sal = Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = getattr(ctypes.windll.crypt32, "CryptProtectData" if proteger else "CryptUnprotectData")
    if not fn(ctypes.byref(ent), None, None, None, None, 1, ctypes.byref(sal)):
        raise OSError("Windows no pudo cifrar o descifrar la clave.")
    try:
        return ctypes.string_at(sal.p, sal.n)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(sal.p, ctypes.c_void_p))


def cifrar(texto):
    if WIN:
        return "dpapi:" + base64.b64encode(_dpapi(texto.encode(), True)).decode()
    return "txt:" + texto


def descifrar(valor):
    tipo, _, resto = valor.partition(":")
    return _dpapi(base64.b64decode(resto), False).decode() if tipo == "dpapi" else resto


def guardar_clave(prov, texto):
    if prov not in VARIABLES and not re.fullmatch(r"x_[a-z0-9_]{1,24}", prov):
        raise ValueError("Proveedor desconocido.")
    with LOCK:
        claves = dict(config()["claves"])
        if texto:
            claves[prov] = cifrar(texto.strip())
        else:
            claves.pop(prov, None)
        set_config(claves=claves)


def clave(prov):
    if os.environ.get(VARIABLES.get(prov, "")):
        return os.environ[VARIABLES[prov]]
    valor = config()["claves"].get(prov)
    try:
        return descifrar(valor) if valor else ""
    except (OSError, ValueError):
        return ""  # archivo copiado desde otra cuenta u otro PC


def migrar():
    """v1 guardaba la clave de Claude sin cifrar en api_key: pasa a cifrada y se borra el original."""
    from .base import load, save
    with LOCK:
        crudo = load("config.json", {})
        if "api_key" in crudo:
            vieja = crudo.pop("api_key")
            if vieja:
                crudo.setdefault("claves", {}).setdefault("claude", cifrar(vieja))
            crudo.pop("model", None)
            save("config.json", crudo)


SENSIBLE = [r"\b(sk|gsk|ghp|AIza)[-_A-Za-z0-9]{16,}", r"\b(?:\d[ -]?){13,19}\b",
            r"(?i)\b(contrase[ñn]a|password|clave|pin|cvv|token)\b(\s+\S+){0,4}?\s*(es|son|:|=)\s*\S+"]


def es_sensible(texto):
    return any(re.search(p, texto) for p in SENSIBLE)


def censurar(texto):
    for p in SENSIBLE:
        texto = re.sub(p, "[dato sensible omitido]", texto)
    return texto
