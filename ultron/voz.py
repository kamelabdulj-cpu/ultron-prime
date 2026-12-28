"""Voz a texto en este PC con whisper.cpp. El audio no sale del equipo y se borra al terminar."""
import hashlib, os, re, subprocess, threading, urllib.request, uuid
from pathlib import Path
from .base import DATA, WIN, config

MODELOS = {"base": ("ggml-base.bin", "465707469ff3a37a2b9b8d8f89f2f99de7299dac", 142),
           "small": ("ggml-small.bin", "55356645c2b361a969dfd0ef2c5a50d530afd8d5", 466)}
ORIGEN = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
DESCARGA = {"activa": False, "pct": 0, "error": ""}
_uno = threading.Lock()


def programa():
    p = os.environ.get("ULTRON_WHISPER")
    return p if p and Path(p).is_file() else None


def modelo():
    f = DATA / "voz" / MODELOS.get(config()["voz"].get("modelo"), MODELOS["base"])[0]
    return f if f.is_file() else None


def estado():
    return {"programa": bool(programa()), "modelo": bool(modelo()), "listo": bool(programa() and modelo()),
            "tamanos": {k: v[2] for k, v in MODELOS.items()}, "descarga": dict(DESCARGA), "ajustes": config()["voz"]}


def descargar(nombre):
    """Descarga verificada con la huella publicada por whisper.cpp."""
    archivo, sha, _ = MODELOS[nombre]
    if DESCARGA["activa"]:
        return
    DESCARGA.update(activa=True, pct=0, error="")

    def tarea():
        d = DATA / "voz"
        d.mkdir(exist_ok=True)
        tmp = d / (archivo + ".tmp")
        try:
            h, n = hashlib.sha1(), 0
            with urllib.request.urlopen(ORIGEN + archivo, timeout=30) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("content-length") or 0)
                while b := r.read(1 << 18):
                    f.write(b)
                    h.update(b)
                    n += len(b)
                    DESCARGA["pct"] = round(100 * n / total) if total else 0
            if h.hexdigest() != sha:
                raise ValueError("el archivo descargado no coincide con el original")
            tmp.replace(d / archivo)
        except Exception as e:
            DESCARGA["error"] = f"No se pudo descargar: {e}"
            tmp.unlink(missing_ok=True)
        DESCARGA["activa"] = False
    threading.Thread(target=tarea, daemon=True).start()


def _contexto(octetos):
    """Whisper analiza 30 s (1500 pasos) aunque la frase dure 2. Se le pide lo que dura el audio (16 kHz, 16 bits, mono) y un margen."""
    return max(512, min(1500, octetos * 50 // 32000 + 150))


def transcribir(wav):
    if not (programa() and modelo()):
        raise RuntimeError("Falta descargar el modelo de voz.")
    if wav[:4] != b"RIFF" or len(wav) > 2_000_000:
        raise ValueError("Audio no válido.")
    f = DATA / f"voz_{uuid.uuid4().hex}.wav"
    try:
        f.write_bytes(wav)
        with _uno:
            r = subprocess.run([programa(), "-m", str(modelo()), "-f", str(f), "-l", "es", "-nt", "-np", "-t", str(max(2, min(6, (os.cpu_count() or 4) // 2))),
                                "-ac", str(_contexto(len(wav))), "-bs", "1", "-bo", "1", "-nf",
                                "--prompt", "Tron, abre YouTube. Ultron, sube el volumen."],
                               capture_output=True, timeout=60, creationflags=0x08000000 if WIN else 0)
        if r.returncode:
            raise RuntimeError("El reconocimiento de voz falló: " + r.stderr.decode("utf-8", "replace")[-200:])
        return limpiar(r.stdout.decode("utf-8", "replace"))
    finally:
        f.unlink(missing_ok=True)


def limpiar(t):
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)|♪", " ", t)  # [Música], (risas)
    t = re.sub(r"\s+", " ", t).strip(" -")
    t = re.sub(r"\b(recu[eé]rda|av[ií]sa) me\b", lambda m: {"r": "recuérdame", "a": "avísame"}[m[1][0].lower()], t, flags=re.I)
    t = re.sub(r"\ba la (?=(?:[2-9]|1[0-2])\b)", "a las ", t)  # «a la 7»: solo la una va en singular
    return "" if re.search(r"subt[ií]tulos|amara\.org|gracias por ver", t, re.I) else t


def orden(t):
    """Texto tras «Tron» o «Ultron»; None si no se dijo la palabra al principio."""
    m = re.match(r"\W*(?:oye|hey|ok|hola)?\W*(?:ul|uno? )?\s?tr[oó]n+\b[\s,.:;!¡¿?]*(.*)$", t, re.I | re.S)
    return m[1].strip() if m else None
