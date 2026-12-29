"""Descarga e instala lo que ULTRON usa en este PC: la IA local, Image Studio y la voz.
Cada archivo viene de su página oficial y se comprueba con su huella antes de usarlo. Lo que se corta, sigue donde quedó."""
import ctypes, hashlib, http.client, os, shutil, subprocess, threading, time, urllib.error, urllib.request, zipfile
from pathlib import Path
from . import avisos, estudio, local
from .base import DATA, WIN, carpeta_modelos, config, set_config

HF, GH = "https://huggingface.co/", "https://github.com/"
# Cada enlace lleva la versión exacta que corresponde a su huella: con «main», si el autor cambia el archivo, la descarga nunca coincide.
LLAMA = GH + "ggml-org/llama.cpp/releases/download/b13738/"
QWEN, LIBRE = HF + "unsloth/Qwen4-35B-A3B-GGUF/resolve/252c8a4e6592fd0e6e9a603f0230eb55eddcbe5c/", HF + "SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/f0341d188c5a9b7b1189705216afc071a94646c7/UD-Q2_K_XL/"
FOOOCUS = "ae05379cc97bc4361ec8b4ec90193dab21be763f"   # Fooocus 2.5.5
MARGEN = 5 << 30         # lo que se deja libre en el disco para que Windows no sufra
INTENTOS = 8
TAR = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"

_ia = lambda *p: local.carpeta().joinpath(*p)
_fo = lambda *p: estudio.fooocus().joinpath(*p)


def _p(nombre, url, octetos, sha, destino, extra=None):
    """destino: función que da el archivo final. extra: cómo se abre si es un paquete y qué archivo demuestra que quedó instalado."""
    return {"nombre": nombre, "url": url, "bytes": octetos, "sha": sha, "destino": destino, **(extra or {})}


_modelo = lambda nombre, url, octetos, sha: _p(nombre, url + nombre, octetos, sha, lambda: _ia("modelo", nombre))
_red = lambda nombre, url, octetos, sha, *sitio: _p(nombre, url, octetos, sha, lambda: _fo("models", *sitio, nombre))
_motor = lambda nombre, octetos, sha, prueba: _p(nombre, LLAMA + nombre, octetos, sha, lambda: _ia("llama.cpp"), {"abrir": "zip", "prueba": prueba})

PIEZAS = {
    "llama_nvidia": _motor("llama-b13738-bin-win-cuda-12.4-x64.zip", 394057592, "bffb8db13cc10ddf6e7cf752851b9fe1f745694e03511e7dc1c45d103ccaba78", "ggml-cuda.dll"),
    "llama_cuda": _motor("cudart-llama-bin-win-cuda-12.4-x64.zip", 391443627, "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6", "cublas64_12.dll"),
    "llama_vulkan": _motor("llama-b13738-bin-win-vulkan-x64.zip", 31199915, "6d4644a623243b511baaab0865989dc9a4c758c76dee8471bfe7eb892e7439a7", "llama-server.exe"),
    "qwen1": _modelo("Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf", QWEN + "UD-Q2_K_XL/", 16161538144, "f24fad17c2c44302e95b501338790ab60b71da283e91460c4222a420cf01d406"),
    "qwen2": _modelo("Qwen4-35B-A3B-UD-Q2_K_XL-00002-of-00002.gguf", QWEN + "UD-Q2_K_XL/", 11520258240, "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"),
    "ojos": _modelo("mmproj-BF16.gguf", QWEN, 902822144, "db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e"),
    "libre1": _modelo("Qwen4-35B-A3B-abliterated-UD-Q2_K_XL-00001-of-00002.gguf", LIBRE, 16161538144, "d0ddbf1635bbb9fc23172aeb1d9782d3634bab620a6869268a13f3fe01218339"),
    "libre2": _modelo("Qwen4-35B-A3B-abliterated-UD-Q2_K_XL-00002-of-00002.gguf", LIBRE, 11520258240, "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"),
    # Los autores no publican huella de este paquete: se comprueban el tamaño y las sumas que lleva dentro cada archivo.
    "fooocus": _p("Fooocus_win64_2-5-0.7z", GH + "lllyasviel/Fooocus/releases/download/v2.5.0/Fooocus_win64_2-5-0.7z", 1999790243, None, lambda: _fo().parent,
                  {"abrir": "7z", "raiz": "Fooocus_win64_2-5-0", "prueba": "python_embeded/python.exe", "abierto": 6_000_000_000}),
    "fooocus_al_dia": _p("Fooocus-2.5.5.zip", f"https://codeload.github.com/lllyasviel/Fooocus/zip/{FOOOCUS}", 0, None, lambda: _fo(),
                         {"abrir": "zip", "raiz": f"Fooocus-{FOOOCUS}", "listo": lambda: estudio.version_fooocus() == "2.5.5"}),
    "juggernaut": _red("juggernautXL_v8Rundiffusion.safetensors", HF + "lllyasviel/fav_models/resolve/9ed0826762ff6a535ad09c8ead37b63170768b61/fav/juggernautXL_v8Rundiffusion.safetensors", 7105348592, "aeb7e9e6897a1e58b10494bd989d001e3d4bc9b634633cd7b559838f612c2867", "checkpoints"),
    "relleno": _red("inpaint_v26.fooocus.patch", HF + "lllyasviel/fooocus_inpaint/resolve/74bbcc070e55219adb9b6c3b0d035b34e3697d1d/inpaint_v26.fooocus.patch", 1323362033, "f8657a025104e22d70f9c060635d8e8c2196f433871a2f68dc40abd2171f0d59", "inpaint"),
    "relleno2": _red("fooocus_inpaint_head.pth", HF + "lllyasviel/fooocus_inpaint/resolve/74bbcc070e55219adb9b6c3b0d035b34e3697d1d/fooocus_inpaint_head.pth", 52602, "32f7f838e0c6d8f13437ba8411e77a4688d77a2e34df8857e4ef4d51f6b97692", "inpaint"),
    "puente": _red("xl-to-v1_interposer-v4.0.safetensors", HF + "mashb1t/misc/resolve/f93e6891b34e7acd732c52e3274c0c2a2ec836d4/xl-to-v1_interposer-v4.0.safetensors", 5667280, "da4c2d772c621134ba1a2d961a439cbc4b4c85c43aae1197ab3c024e2a3efa57", "vae_approx"),
    "sam": _red("sam_vit_b_01ec64.pth", HF + "mashb1t/misc/resolve/f93e6891b34e7acd732c52e3274c0c2a2ec836d4/sam_vit_b_01ec64.pth", 375042383, "ec2df62732614e57411cdcf32a23ffdf28910380d03139ee0f4fcbe91eb8c912", "sam"),
    "voz": _p("ggml-base.bin", HF + "ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base.bin", 147951465, "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe", lambda: DATA / "voz" / "ggml-base.bin"),
}

PAQUETES = {
    "voz": {"nombre": "Voz", "para": "Entiende lo que dices sin enviar el audio a internet.", "piezas": ["voz"], "fuentes": [["Whisper", HF + "ggerganov/whisper.cpp"]]},
    "imagenes": {"nombre": "Image Studio", "para": "Edita fotos: quitar cosas, cambiar fondos, retocar una zona.", "piezas": ["fooocus", "fooocus_al_dia", "juggernaut", "relleno", "relleno2", "puente", "sam"],
                 "fuentes": [["Fooocus (GPL-3.0)", GH + "lllyasviel/Fooocus"], ["Juggernaut XL v8", HF + "RunDiffusion/Juggernaut-XL-v8"], ["Segment Anything", GH + "facebookresearch/segment-anything"]]},
    "ia": {"nombre": "IA de este PC", "para": "Conversa, ve imágenes y prepara las ediciones sin internet ni claves. Image Studio la usa para entender lo que pides con palabras.", "piezas": ["MOTOR", "ojos", "qwen1", "qwen2"],
           "fuentes": [["Qwen4 35B (Apache 2.0)", HF + "unsloth/Qwen4-35B-A3B-GGUF"], ["llama.cpp (MIT)", GH + "ggml-org/llama.cpp"]]},
    "ia_libre": {"nombre": "IA sin restricciones", "para": "Opcional. Una variante del mismo modelo que casi nunca se niega a responder. Lo que haga con ella es cosa tuya; Image Studio mantiene sus límites.",
                 "piezas": ["MOTOR", "ojos", "libre1", "libre2"], "fuentes": [["Qwen4 35B abliterated (Apache 2.0)", HF + "SC117/Qwen4-35B-A3B-abliterated-UD-GGUF"]]},
}
RECOMENDADO = ["voz", "imagenes", "ia"]
NADA = {"fase": "", "paquete": "", "pieza": "", "hecho": 0, "total": 0, "velocidad": 0, "cola": []}
T = {**NADA, "error": "", "fallo": ""}
_uno, _cortar = threading.Lock(), threading.Event()


class Cortado(Exception):
    pass


class Fallo(Exception):
    """Algo que el usuario tiene que saber tal cual."""


# ---------- qué hay ----------
def nvidia():
    return estudio.recursos()["vram_total"] is not None


def piezas(paquete):
    out = []
    for k in PAQUETES[paquete]["piezas"]:
        out += (["llama_nvidia", "llama_cuda"] if nvidia() else ["llama_vulkan"]) if k == "MOTOR" else [k]
    return out


def listo(k):
    p = PIEZAS[k]
    if "listo" in p:
        return p["listo"]()
    f = p["destino"]() / p["prueba"] if "prueba" in p else p["destino"]()
    try:
        return f.is_file() and ("prueba" in p or f.stat().st_size == p["bytes"])
    except OSError:
        return False


def _parte(k):
    """Los paquetes se guardan aparte hasta abrirlos; los modelos, junto a su sitio, para no copiarlos entre discos."""
    p = PIEZAS[k]
    return carpeta_modelos() / "descargas" / (p["nombre"] + ".parte") if "abrir" in p else p["destino"]().with_name(p["nombre"] + ".parte")


def _bajado(k):
    try:
        return _parte(k).stat().st_size
    except OSError:
        return 0


def _gemela(k):
    """Un archivo idéntico ya instalado: los dos modelos de IA comparten la segunda mitad."""
    sha = PIEZAS[k]["sha"]
    return next((o for o in PIEZAS if o != k and sha and PIEZAS[o]["sha"] == sha and listo(o)), None)


def faltan(paquetes):
    return [k for k in dict.fromkeys(k for p in paquetes for k in piezas(p)) if not listo(k)]


def _pendiente(ks):
    """Octetos por descargar. Lo que se repite dentro del mismo encargo cuenta una vez."""
    vistos, n = set(), 0
    for k in ks:
        sha = PIEZAS[k]["sha"]
        if not (sha and sha in vistos) and not _gemela(k):
            n += max(0, PIEZAS[k]["bytes"] - _bajado(k))
        vistos.add(sha)
    return n


def _raiz(p):
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def libre():
    return shutil.disk_usage(_raiz(carpeta_modelos())).free


def _sitio(ks):
    """Lo que hace falta en cada disco: [(carpeta, octetos)]. Un paquete ocupa lo comprimido y lo abierto a la vez."""
    por = {}
    for k in ks:
        p, r = PIEZAS[k], _raiz(PIEZAS[k]["destino"]())
        d = r.stat().st_dev
        por.setdefault(d, [r, 0])[1] += _pendiente([k]) + p.get("abierto", p["bytes"] * 2 if "abrir" in p else 0)
    return [tuple(x) for x in por.values()]


def consejo(paquete):
    """(nivel, texto) según este PC. Las cifras de la IA son las del equipo donde se probó: 24 GB de RAM y 8 GB de gráfica."""
    r = estudio.recursos()
    ram, vram = r["ram_total"] / 2 ** 30, (r["vram_total"] or 0) / 2 ** 30
    if paquete == "voz":
        return "si", "Va bien en cualquier PC."
    if paquete == "imagenes":
        if not vram:
            return "no", "Necesita una gráfica NVIDIA y no encuentro ninguna."
        return ("si", f"Tu gráfica de {vram:.0f} GB sirve.") if vram >= 5.5 else ("justo", f"Tu gráfica tiene {vram:.0f} GB: irá lento.") if vram >= 3.5 else ("no", f"Tu gráfica tiene {vram:.0f} GB y hacen falta 4.")
    if ram < 15:
        return "no", f"Tienes {ram:.0f} GB de memoria y este modelo necesita unos 24. Usa el modo gratuito en línea, en Ajustes."
    if ram < 22:
        return "justo", f"Tienes {ram:.0f} GB de memoria: se probó con 24, así que irá muy lento o no abrirá."
    return ("si", f"Tus {ram:.0f} GB de memoria bastan.") if vram else ("justo", "Sin gráfica NVIDIA funciona, pero lento.")


def vista():
    r = estudio.recursos()
    ps = []
    for k, p in PAQUETES.items():
        ks = piezas(k)
        f = [x for x in ks if not listo(x)]
        n, texto = consejo(k)
        ps.append({"id": k, "nombre": p["nombre"], "para": p["para"], "fuentes": p["fuentes"], "bytes": sum(PIEZAS[x]["bytes"] for x in ks), "pendiente": _pendiente(f), "listo": not f, "empezado": bool(f) and (len(f) < len(ks) or any(_bajado(x) for x in f)),
                   "consejo": texto, "nivel": n, "recomendado": k in RECOMENDADO,
                   "piezas": [{"nombre": PIEZAS[x]["nombre"], "bytes": PIEZAS[x]["bytes"], "listo": x not in f} for x in ks]})
    rec = [k for k in RECOMENDADO if consejo(k)[0] != "no"]
    return {"paquetes": ps, "trabajo": {**T, "cola": list(T["cola"])}, "carpeta": str(carpeta_modelos()), "libre": libre(), "margen": MARGEN,
            "recomendado": {"ids": rec, "bytes": _pendiente(faltan(rec))}, "equipo": {"ram": r["ram_total"], "vram": r["vram_total"]}}


# ---------- órdenes ----------
def instalar(paquete):
    pedidos = [k for k in RECOMENDADO if consejo(k)[0] != "no"] if paquete == "recomendado" else [paquete]
    if any(k not in PAQUETES for k in pedidos):
        raise ValueError("no conozco ese paquete.")
    with _uno:
        if T["fase"]:
            nuevos = [k for k in pedidos if k != T["paquete"] and k not in T["cola"]]
            T["cola"] += nuevos
            return "Lo añadí a la cola de instalación." if nuevos else "Ya lo estoy instalando."
        ks = faltan(pedidos)
        if not ks:
            return "Ya está todo instalado."
        for r, n in _sitio(ks):
            hay = shutil.disk_usage(r).free
            if hay < n + MARGEN:
                raise ValueError(f"no cabe en {r.anchor or r}: necesito {(n + MARGEN) / 1e9:.0f} GB libres y hay {hay / 1e9:.0f}. Libera espacio o elige otro disco en Modelos.")
        _cortar.clear()
        T.update({**NADA, "fase": "preparando", "paquete": pedidos[0], "cola": pedidos[1:], "error": "", "fallo": ""})
    threading.Thread(target=_trabajar, daemon=True).start()
    return f"Empiezo a instalar {', '.join(PAQUETES[k]['nombre'] for k in pedidos)}: {_pendiente(ks) / 1e9:.1f} GB. Puedes seguir usando el PC; te aviso al terminar.".replace(".", ",", 1)


def cancelar():
    if not T["fase"]:
        return "No hay ninguna instalación en marcha."
    _cortar.set()
    return "Instalación en pausa. Lo descargado se conserva y sigue donde quedó."


def poner_carpeta(ruta):
    if T["fase"]:
        raise RuntimeError("espera a que termine la instalación en marcha.")
    p = Path(str(ruta).strip().strip('"'))
    if not p.is_absolute() or str(p).startswith("\\\\"):
        raise ValueError("escribe una carpeta de este PC, por ejemplo D:\\ULTRON.")
    if p == p.parent:
        raise ValueError("elige una carpeta dentro del disco, no el disco entero.")
    try:
        p.mkdir(parents=True, exist_ok=True)
        (p / ".prueba").write_text("")
        (p / ".prueba").unlink()
    except OSError:
        raise ValueError(f"no puedo escribir en {p}.")
    set_config(modelos_en=str(p))
    return f"Los modelos se instalarán en {p}. Lo que ya estaba en otra carpeta no se mueve."


# ---------- trabajo ----------
def _despierto(si):
    """Que Windows no se suspenda a media descarga. La pantalla sí puede apagarse."""
    if WIN:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (1 if si else 0))


def _seguir():
    if _cortar.is_set():
        raise Cortado
    if time.time() - _seguir.visto > 2:
        _seguir.visto = time.time()
        if config()["parada"]:
            raise Cortado


_seguir.visto = 0.0


def _huella(f):
    h, n, total = hashlib.sha256(), 0, f.stat().st_size
    with open(f, "rb") as a:
        while b := a.read(4 << 20):
            _seguir()
            h.update(b)
            n += len(b)
            T.update(hecho=n, total=total)
    return h


def _bajar(k):
    """Deja el archivo completo y comprobado en su .parte y lo devuelve."""
    p, f = PIEZAS[k], _parte(k)
    f.parent.mkdir(parents=True, exist_ok=True)
    intentos = 0
    while True:
        hay = _bajado(k)
        if p["bytes"] and hay > p["bytes"] or not p["bytes"] and hay:   # sin tamaño conocido no se puede reanudar
            f.unlink()
            hay = 0
        if p["bytes"] and hay == p["bytes"]:
            break
        T.update(fase="descargando", hecho=hay, total=p["bytes"], velocidad=0)
        try:
            q = urllib.request.Request(p["url"], headers={"User-Agent": "ULTRON", **({"Range": f"bytes={hay}-"} if hay else {})})
            with urllib.request.urlopen(q, timeout=30) as r:
                if hay and r.status != 206:   # el servidor no reanuda: se empieza de nuevo
                    hay = 0
                largo = int(r.headers.get("content-length") or 0)
                if p["bytes"] and largo and hay + largo != p["bytes"]:
                    raise Fallo(f"{p['nombre']} cambió en su página oficial y no lo instalo sin revisarlo. Busca una versión nueva de ULTRON")
                T["total"] = p["bytes"] or largo
                t0, n0 = time.time(), hay
                with open(f, "ab" if hay else "wb") as a:
                    while b := r.read(1 << 20):
                        a.write(b)
                        hay += len(b)
                        _seguir()
                        if (d := time.time() - t0) >= 1:
                            T.update(hecho=hay, velocidad=round((hay - n0) / d))
                            t0, n0 = time.time(), hay
                            intentos = 0
            if not p["bytes"]:
                if largo and hay != largo:
                    raise OSError("se cortó")
                break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 410):
                raise Fallo(f"{p['nombre']} ya no está en su página oficial (error {e.code})")
            if e.code == 416:
                f.unlink(missing_ok=True)
            intentos += 1
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == 28:
                raise Fallo("se llenó el disco")
            intentos += 1
        if intentos >= INTENTOS:
            raise Fallo("se cortó la conexión. Pulsa Continuar y seguirá donde quedó")
        if intentos:
            T["velocidad"] = 0
            _cortar.wait(min(30, 2 ** intentos))
            _seguir()
    if p["sha"]:
        T["fase"] = "comprobando"
        if _huella(f).hexdigest() != p["sha"]:
            f.unlink()
            raise Fallo(f"{p['nombre']} llegó dañado y lo borré. Pulsa Continuar para bajarlo otra vez")
    return f


def _abrir_zip(f, d, raiz):
    """Solo escribe dentro de su carpeta."""
    d.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(f) as z:
        for i in z.infolist():
            _seguir()
            n = i.filename
            if raiz:
                if not n.startswith(raiz + "/"):
                    continue
                n = n[len(raiz) + 1:]
            s = (d / n).resolve()
            if not n or i.is_dir():
                continue
            if not s.is_relative_to(d.resolve()):
                raise Fallo("el paquete trae rutas que no debería")
            s.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as a, open(s, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)


def _abrir_7z(f, d, raiz):
    """Con el tar de Windows, que rechaza rutas fuera de su carpeta. Se abre aparte y se coloca al final, entero o nada."""
    if not TAR.is_file():
        raise Fallo("a este Windows le falta tar.exe; actualízalo a Windows 10 de 2018 o posterior")
    t = d.with_name(d.name + ".abriendo")
    shutil.rmtree(t, ignore_errors=True)
    t.mkdir(parents=True)
    try:
        r = subprocess.Popen([str(TAR), "-xf", str(f), "-C", str(t)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=0x08000000 if WIN else 0)
        lee = []
        h = threading.Thread(target=lambda: lee.append(r.stderr.read()[-600:]), daemon=True)
        h.start()
        try:
            while r.poll() is None:
                _seguir()
                time.sleep(.3)
        except Cortado:
            r.kill()
            r.wait()
            raise
        h.join(5)
        if r.returncode:
            raise Fallo("no pude descomprimir " + f.name.removesuffix(".parte") + ": " + (lee[0].decode("utf-8", "replace").strip()[-200:] if lee else ""))
        d.mkdir(parents=True, exist_ok=True)
        for x in (t / raiz).iterdir():
            if (d / x.name).exists():   # lo que ya había manda: puede tener modelos del usuario
                if x.is_dir():
                    shutil.copytree(x, d / x.name, dirs_exist_ok=True, copy_function=lambda a, b: b if os.path.exists(b) else shutil.copy2(a, b))
            else:
                x.replace(d / x.name)
    finally:
        shutil.rmtree(t, ignore_errors=True)


def _poner(k):
    p = PIEZAS[k]
    T.update(pieza=p["nombre"], hecho=0, total=p["bytes"], velocidad=0)
    d = p["destino"]()
    if g := _gemela(k):
        T["fase"] = "comprobando"
        d.parent.mkdir(parents=True, exist_ok=True)
        d.unlink(missing_ok=True)
        try:
            os.link(PIEZAS[g]["destino"](), d)      # el mismo archivo con dos nombres: no ocupa el doble
            return
        except OSError:
            pass                                    # otro disco o sin enlaces: se descarga
    f = _bajar(k)
    if "abrir" not in p:
        f.replace(d)
        return
    T["fase"] = "descomprimiendo"
    try:
        (_abrir_zip if p["abrir"] == "zip" else _abrir_7z)(f, d, p.get("raiz", ""))
    except zipfile.BadZipFile:
        f.unlink(missing_ok=True)
        raise Fallo(f"{p['nombre']} llegó dañado y lo borré. Pulsa Continuar para bajarlo otra vez")
    if not listo(k):
        raise Fallo(f"{p['nombre']} no trae lo que esperaba")
    f.unlink(missing_ok=True)


def _trabajar():
    hechos = []
    _despierto(True)
    try:
        while True:
            for k in faltan([T["paquete"]]):
                _seguir()
                _poner(k)
            hechos.append(PAQUETES[T["paquete"]]["nombre"])
            with _uno:
                if not T["cola"]:
                    T.update(NADA, cola=[])
                    break
                T["paquete"] = T["cola"].pop(0)
        avisos.avisar("Modelos instalados", ", ".join(hechos) + (" ya se puede usar." if len(hechos) == 1 else " ya se pueden usar."), origen="modelos")
    except Cortado:
        T.update(NADA, cola=[])
    except Exception as e:
        donde = T["paquete"]
        T.update({**NADA, "cola": [], "error": f"No terminé de instalar {PAQUETES[donde]['nombre']}: {e}.", "fallo": donde})
        avisos.avisar("Instalación detenida", T["error"], "alta", origen="modelos")
    finally:
        _despierto(False)
