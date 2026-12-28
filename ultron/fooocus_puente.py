"""Adaptador de Fooocus. Lo ejecuta el Python que trae Fooocus, en un proceso aparte que muere al terminar: así devuelve toda su memoria.
Fooocus 2.5.5 no tiene API propia y la de Gradio son unos 150 valores por posición, distintos en cada versión. Aquí se usa su motor (modules.async_worker) por nombre de atributo.
No cambia ningún archivo de Fooocus ni la configuración del usuario, y no descarga nada: si falta un modelo, lo dice.

uso: python fooocus_puente.py trabajo.json      (con la carpeta de Fooocus como directorio de trabajo)
Escribe en su salida líneas «@@{json}»: avance, zona, hecho o error."""
import json, os, random, sys, time
from pathlib import Path


def decir(**d):
    print("@@" + json.dumps(d, ensure_ascii=False), flush=True)


class Falta(RuntimeError):
    pass


# ---------- imagen y zonas ----------
def abrir(ruta, lado=3072):
    from PIL import Image, ImageOps
    import numpy as np
    Image.MAX_IMAGE_PIXELS = 45_000_000
    im = ImageOps.exif_transpose(Image.open(ruta))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        fondo = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(fondo, im)
    im = im.convert("RGB")
    im.thumbnail((lado, lado), Image.LANCZOS)
    return np.array(im)


def guardar(a, ruta, vista=None):
    from PIL import Image
    im = Image.fromarray(a)
    im.save(ruta)
    if vista:
        im.thumbnail((1280, 1280), Image.LANCZOS)
        im.save(vista, quality=90)


def recortes(forma, zonas):
    """Cajas del plan (0 a 1000) a píxeles."""
    H, W = forma[:2]
    for z in zonas:
        x1, y1, x2, y2 = z["caja"]
        yield z, int(x1 * W / 1000), int(y1 * H / 1000), max(int(x2 * W / 1000), int(x1 * W / 1000) + 2), max(int(y2 * H / 1000), int(y1 * H / 1000) + 2)


def silueta(img, zonas, sam="", entero=False, partes=None):
    """Máscara (0 o 255) de lo que hay dentro de las cajas. Con SAM si está instalado; si no, con GrabCut de OpenCV, que es menos fino."""
    import cv2, numpy as np
    H, W = img.shape[:2]
    total = np.zeros((H, W), np.uint8)
    if not zonas:
        return total, ""
    if any(z.get("forma") == "caja" for z in zonas):
        for z, x1, y1, x2, y2 in recortes(img.shape, [z for z in zonas if z.get("forma") == "caja"]):
            total[y1:y2, x1:x2] = 255
        zonas = [z for z in zonas if z.get("forma") != "caja"]
        if not zonas:
            return total, "caja"
    if sam and Path(sam).is_file():
        import torch
        from segment_anything import SamPredictor, sam_model_registry
        m = sam_model_registry["vit_b"](checkpoint=sam)
        d = SamPredictor(m.to("cuda" if torch.cuda.is_available() else "cpu"))
        d.set_image(img)
        for z, *c in recortes(img.shape, zonas):
            masc, nota, _ = d.predict(box=np.array(c), multimask_output=True)
            # de las tres propuestas, la que abarca más objeto sin ser claramente peor; luego se cierran los huecos del borde
            buenas = [q for q, s in zip(masc, nota) if s >= nota.max() - .12]
            g = max(3, round(max(H, W) / 60)) | 1
            # al proteger se quiere justo lo señalado (el café, no la taza que lo contiene)
            q = (max(buenas, key=lambda x: x.sum()) if partes is None else masc[int(nota.argmax())]).astype(np.uint8)
            q = cv2.morphologyEx(cv2.copyMakeBorder(q, g, g, g, g, cv2.BORDER_REPLICATE), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (g, g)))[g:-g, g:-g] * 255
            total |= q
            if partes is not None:
                partes.append(q)
        del d, m
        torch.cuda.empty_cache()
        metodo = "SAM"
    else:
        e = min(1, 720 / max(H, W))
        chica = cv2.cvtColor(cv2.resize(img, (max(8, int(W * e)), max(8, int(H * e))), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR)
        h, w = chica.shape[:2]
        # la IA da cajas muy justas; con un 3 % más entra el objeto entero y algo de fondo con que compararlo
        # para quitar algo se juntan varios márgenes: es peor dejar un trozo que borrar un poco de más
        holgadas = [{**z, "caja": [max(0, z["caja"][0] - g), max(0, z["caja"][1] - g), min(1000, z["caja"][2] + g), min(1000, z["caja"][3] + g)]} for z in zonas for g in ((20, 30, 45) if entero else (30,))]
        for z, x1, y1, x2, y2 in recortes(chica.shape, holgadas):
            g = np.full((h, w), cv2.GC_BGD, np.uint8)
            g[y1:y2, x1:x2] = cv2.GC_PR_FGD
            if (x2 - x1) * (y2 - y1) > .97 * h * w:  # sin fondo alrededor no hay de qué aprender
                total[:] = 255
                continue
            try:
                cv2.setRNGSeed(1)
                cv2.grabCut(chica, g, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
                s = np.isin(g, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
            except cv2.error:
                s = np.zeros((h, w), np.uint8)
            if s.sum() < .12 * (x2 - x1) * (y2 - y1):  # no supo separarlo: la caja entera, que nunca deja nada a medias
                s[y1:y2, x1:x2] = 1
            s = cv2.morphologyEx(cv2.morphologyEx(s, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
            total |= (cv2.resize(s.astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC) > .5).astype(np.uint8) * 255
        metodo = "GrabCut"
    return total, metodo


def crecer(m, px):
    import cv2, numpy as np
    if not px:
        return m
    n = np.ones((abs(px) * 2 + 1,) * 2, np.uint8)
    return cv2.dilate(m, n) if px > 0 else cv2.erode(m, n)


def fundir(antes, despues, masc):
    """Fuera de la máscara quedan los píxeles originales, exactos. El borde se difumina hacia dentro de la zona editada."""
    import cv2, numpy as np
    r = max(1, round(max(antes.shape[:2]) / 500))
    a = cv2.GaussianBlur(crecer(masc, -r).astype(np.float32) / 255, (0, 0), r / 2 + .5)
    a[masc == 0] = 0
    a = a[:, :, None]
    return np.clip(antes * (1 - a) + despues * a + .5, 0, 255).astype(np.uint8)


def ajustar(img, p):
    """Ajustes de fotografía, sin IA: brillo, contraste, saturación, temperatura (de -1 a 1) y viñeta (de 0 a 1)."""
    import numpy as np
    v = lambda k: float(p.get(k) or 0)
    a = img.astype(np.float32) / 255
    if v("brillo"):
        a = a ** (2 ** (-v("brillo")))
    if v("contraste"):
        a = (a - .5) * (1 + v("contraste") * .6) + .5
    if v("temperatura"):
        a = a * np.array([1 + .16 * v("temperatura"), 1, 1 - .16 * v("temperatura")], np.float32)
    if v("saturacion"):
        g = (a @ np.array([.299, .587, .114], np.float32))[:, :, None]
        a = g + (a - g) * (1 + v("saturacion"))
    if v("vineta"):
        H, W = a.shape[:2]
        y, x = np.ogrid[-1:1:H * 1j, -1:1:W * 1j]
        a = a * (1 - np.clip(v("vineta"), 0, 1) * .75 * np.clip((x * x + y * y) / 2, 0, 1) ** 1.2)[:, :, None].astype(np.float32)
    return np.clip(a * 255 + .5, 0, 255).astype(np.uint8)


def tenir(img, zona, color, fuerza=1.0):
    """Cambia el color de lo recortado sin redibujarlo: mantiene forma, sombras y brillos."""
    import cv2, numpy as np
    lab = lambda x: cv2.cvtColor(x.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    a, c = lab(img), lab(np.array([[[int(color[i:i + 2], 16) for i in (1, 3, 5)]]], np.uint8))[0, 0]
    croma = float(np.hypot(c[1], c[2]))
    if croma > 68:   # un color puro de pantalla no existe en un objeto fotografiado
        c = np.array([c[0] if c[0] > 40 else 40, c[1] * 68 / croma, c[2] * 68 / croma], np.float32)
        if c[2] < -40 and c[1] > 20:   # el azul puro vira a morado al aclararse
            c[1] = 12
    L, r = a[:, :, 0], a.copy()
    medio = float(np.median(L[zona > 0]))
    r[:, :, 0] = np.clip(L + .7 * (c[0] - medio) * np.clip(1 - (L / 100) ** 4, 0, 1) * np.clip(L / max(medio, 1), 0, 1), 0, 100)
    viva = np.clip(r[:, :, 0] / max(float(c[0]), 1), 0, 1) ** .7 * np.clip(1 - (L / 100) ** 10, 0, 1)   # lo muy oscuro y los reflejos apenas tienen color
    r[:, :, 1], r[:, :, 2] = c[1] * viva, c[2] * viva
    r = np.clip(cv2.cvtColor(r, cv2.COLOR_LAB2RGB), 0, 1) * 255
    return np.clip(img * (1 - fuerza) + r * fuerza + .5, 0, 255).astype(np.uint8)


def tocar_zona(zona, protege):
    """Lo protegido sale de la zona, salvo que sea algo más grande que la contiene: proteger el plato no impide cambiar la taza que está encima."""
    return bool((protege > 0).sum() < (zona > 0).sum())


def calentar(ruta):
    """Lee el modelo de corrido. Si no, Windows lo trae a trozos de 4 KB mientras se carga y tarda minutos en vez de segundos."""
    import psutil
    if psutil.virtual_memory().available < os.path.getsize(ruta) * 1.2:
        return
    trozo, leido, total, antes = bytearray(16 << 20), 0, os.path.getsize(ruta), -1
    with open(ruta, "rb", buffering=0) as f:
        while n := f.readinto(trozo):
            leido += n
            if (q := 5 * (20 * leido // total)) != antes:
                antes = q
                decir(tipo="carga", pct=q, texto=f"Leyendo {os.path.basename(ruta)}: {leido >> 20} de {total >> 20} MB")


# ---------- motor ----------
class Motor:
    def __init__(self, t):
        self.t = t
        raiz = Path.cwd()
        sys.path.insert(0, str(raiz))
        sys.argv = ["ultron", "--disable-in-browser", "--disable-analytics", "--disable-preset-download", "--always-offload-from-vram"]
        os.environ.update(PYTORCH_ENABLE_MPS_FALLBACK="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", GRADIO_ANALYTICS_ENABLED="False", GRADIO_SERVER_PORT="7865")
        m, dir_ = raiz / "models", Path(t["carpeta"])
        (dir_ / "fooocus").mkdir(parents=True, exist_ok=True)
        d = lambda x: str(m / x)
        cfg = {"path_checkpoints": t.get("checkpoints") or [d("checkpoints")], "path_loras": [str(m / "loras")], "path_embeddings": str(m / "embeddings"), "path_vae_approx": d("vae_approx"), "path_vae": str(m / "vae"),
               "path_upscale_models": d("upscale_models"), "path_inpaint": d("inpaint"), "path_controlnet": str(m / "controlnet"), "path_clip_vision": str(m / "clip_vision"),
               "path_fooocus_expansion": str(Path(d("prompt_expansion")) / "fooocus_expansion"), "path_wildcards": str(raiz / "wildcards"), "path_safety_checker": str(m / "safety_checker"), "path_sam": str(m / "sam"),
               "path_outputs": str(dir_ / "fooocus"), "temp_path": str(dir_ / "fooocus" / "tmp"), "temp_path_cleanup_on_launch": False, "default_model": t["modelo"], "default_refiner": "None"}
        f = dir_ / "fooocus" / "config.json"
        f.write_text(json.dumps(cfg), encoding="utf-8")
        os.environ.update(config_path=str(f), config_example_path=str(dir_ / "fooocus" / "ejemplo.txt"))
        import modules.model_loader as ml

        def solo_local(url, *, model_dir, progress=True, file_name=None):
            r = os.path.abspath(os.path.join(model_dir, file_name or url.rsplit("/", 1)[-1]))
            if not os.path.exists(r):
                raise Falta(f"a Fooocus le falta el modelo {os.path.basename(r)}")
            return r
        ml.load_file_from_url = solo_local
        import args_manager  # noqa: F401  lee sys.argv
        import modules.config as config
        config.update_files()
        if t["modelo"] not in config.model_filenames:
            raise Falta(f"no está el modelo {t['modelo']}")
        calentar(next(f for c in cfg["path_checkpoints"] if (f := os.path.join(c, t["modelo"])) and os.path.isfile(f)))
        import fooocus_version, modules.flags as flags
        import modules.async_worker as worker  # arranca su propio hilo
        self.config, self.flags, self.worker, self.version = config, flags, worker, fooocus_version.version

    def tarea(self, positivo, negativo, **mas):
        c, f, t = self.config, self.flags, self.worker.AsyncTask([])
        from modules.meta_parser import MetadataScheme
        t.args = [1]
        base = dict(generate_image_grid=False, prompt=positivo, negative_prompt=negativo, style_selections=["Fooocus Enhance"], performance_selection=f.Performance.SPEED, steps=30, original_steps=30,
                    aspect_ratios_selection="1024×1024", image_number=1, output_format="png", seed=random.randint(0, 2 ** 31), read_wildcards_in_order=False, sharpness=2.0, cfg_scale=4.0,
                    base_model_name=self.t["modelo"], refiner_model_name="None", refiner_switch=.8, loras=[], input_image_checkbox=False, current_tab="uov", uov_method=f.disabled, uov_input_image=None,
                    outpaint_selections=[], inpaint_input_image=None, inpaint_additional_prompt="", inpaint_mask_image_upload=None, disable_preview=True, disable_intermediate_results=True, disable_seed_increment=False,
                    black_out_nsfw=False, adm_scaler_positive=1.5, adm_scaler_negative=.8, adm_scaler_end=.3, adaptive_cfg=c.default_cfg_tsnr, clip_skip=c.default_clip_skip, sampler_name=c.default_sampler,
                    scheduler_name=c.default_scheduler, vae_name=f.default_vae, overwrite_step=-1, overwrite_switch=-1, overwrite_width=-1, overwrite_height=-1, overwrite_vary_strength=-1, overwrite_upscale_strength=-1,
                    mixing_image_prompt_and_vary_upscale=False, mixing_image_prompt_and_inpaint=False, debugging_cn_preprocessor=False, skipping_cn_preprocessor=False, canny_low_threshold=64, canny_high_threshold=128,
                    refiner_swap_method=f.refiner_swap_method, controlnet_softness=.25, freeu_enabled=False, freeu_b1=1.01, freeu_b2=1.02, freeu_s1=.99, freeu_s2=.95, debugging_inpaint_preprocessor=False,
                    inpaint_disable_initial_latent=False, inpaint_engine="v2.6", inpaint_strength=1.0, inpaint_respective_field=.618, inpaint_advanced_masking_checkbox=False, invert_mask_checkbox=False,
                    inpaint_erode_or_dilate=0, save_final_enhanced_image_only=False, save_metadata_to_images=False, metadata_scheme=MetadataScheme.FOOOCUS, cn_tasks={x: [] for x in f.ip_list}, debugging_dino=False,
                    dino_erode_or_dilate=0, debugging_enhance_masks_checkbox=False, enhance_input_image=None, enhance_checkbox=False, enhance_uov_method=f.disabled, enhance_uov_processing_order=f.enhancement_uov_before,
                    enhance_uov_prompt_type=f.enhancement_uov_prompt_type_original, enhance_ctrls=[], should_enhance=False, images_to_enhance_count=0, enhance_stats={}, performance_loras=[])
        for k, v in {**base, **mas}.items():
            setattr(t, k, v)
        return t

    def generar(self, tarea, paso):
        """Espera el resultado y va contando el avance. Devuelve las imágenes."""
        self.worker.async_tasks.append(tarea)
        ultimo, limite = "", time.time() + 1500
        while time.time() < limite:
            if not tarea.yields:
                time.sleep(.05)
                continue
            que, d = tarea.yields.pop(0)
            if que == "preview":
                linea = f"{int(d[0])} {d[1]}"
                if linea != ultimo:
                    ultimo = linea
                    decir(tipo="avance", paso=paso, pct=min(99, int(d[0])), texto=str(d[1])[:120])
            elif que == "finish":
                hechas = [x for x in d if isinstance(x, str) and os.path.isfile(x)]
                if not hechas:
                    raise RuntimeError("Fooocus terminó sin ninguna imagen; el detalle está en fooocus.log")
                return hechas
        raise RuntimeError("Fooocus tardó más de 25 minutos")


GENERATIVAS = {"fondo", "eliminar", "cambiar", "anadir", "ampliar", "estilo", "mejorar", "variar"}


def ejecutar(motor, img, p, n, t):
    """Un paso del plan. Devuelve la lista de resultados (uno, salvo en «variar»)."""
    import cv2, numpy as np
    tec, dir_ = p["tecnica"], Path(t["carpeta"])
    H, W = img.shape[:2]
    if p.get("mascara"):   # pintada a mano: manda tal cual, sin recortes automáticos
        a = cv2.imdecode(np.frombuffer((dir_ / p["mascara"]).read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
        if a is None:
            raise ValueError("no pude leer la zona pintada")
        zona, metodo = (cv2.resize(a, (W, H), interpolation=cv2.INTER_LINEAR) > 127).astype(np.uint8) * 255, "pincel"
        if p.get("invertir"):
            zona = 255 - zona
        protege = np.zeros_like(zona)
    else:
        partes = []
        protege, _ = silueta(img, p.get("proteger", []), t.get("sam", ""), False, partes)
        zona, metodo = silueta(img, p.get("zonas", []), t.get("sam", ""), tec == "eliminar")
    if tec == "fondo" and not p.get("mascara"):
        if not zona.any():
            raise ValueError("el plan no dice a quién proteger del cambio de fondo")
        zona = 255 - zona
    elif not zona.any():
        zona[:] = 255
    if tec == "eliminar" and not p.get("mascara"):
        zona = crecer(zona, max(4, round(max(H, W) / 80)))
    if protege.any() and (tec == "fondo" or tocar_zona(zona, protege)):
        zona[crecer(protege, 2) > 0] = 0
    elif protege.any() and not p.get("mascara"):   # juntas abultan más que la zona: se mira cada una por separado
        entera = zona.copy()
        for q in partes:
            if q.any() and tocar_zona(entera, q):
                zona[crecer(q, 2) > 0] = 0
    if p.get("margen"):
        zona = crecer(zona, round(p["margen"] * max(H, W) / 1000))
    if not zona.any():
        raise ValueError("no queda nada que editar: lo que hay que cambiar está dentro de lo protegido")
    parcial = bool((zona == 0).any())
    p["_zona"] = zona
    if parcial:
        guardar(np.dstack([zona] * 3), dir_ / f"mascara_{n}.png")
        decir(tipo="zona", paso=n, archivo=f"mascara_{n}.png", pct=round(100 * float((zona > 0).mean()), 1), metodo=metodo or "protección")
    if tec in ("ajuste", "tinte"):
        r = ajustar(img, p.get("ajustes") or {}) if tec == "ajuste" else tenir(img, zona, p["color"], float(p.get("fuerza") or 1) if p.get("forzada") else 1)
        return [fundir(img, r, zona) if parcial else r]
    m, pos, neg, fuerza = motor(), p.get("positivo", ""), p.get("negativo", ""), float(p.get("fuerza") or 0)
    if tec == "ampliar":
        lados = {"arriba": "top", "abajo": "bottom", "izquierda": "left", "derecha": "right"}
        tarea = m.tarea(pos, neg, input_image_checkbox=True, current_tab="inpaint", inpaint_input_image={"image": img, "mask": np.zeros_like(img)}, outpaint_selections=[lados[x] for x in p["lados"]])
        return [abrir(m.generar(tarea, n)[0])]
    if tec == "mejorar":
        f = m.flags
        tarea = m.tarea(pos, neg, input_image_checkbox=True, uov_input_image=img, uov_method=f.upscale_fast if max(H, W) > 1400 or not fuerza else f.upscale_15)
        return [abrir(m.generar(tarea, n)[0], 6144)]
    if tec in ("estilo", "variar"):
        f = m.flags
        tarea = m.tarea(pos, neg, input_image_checkbox=True, uov_input_image=img, uov_method=f.subtle_variation, overwrite_vary_strength=min(.95, .35 + .6 * (fuerza or .5)) if tec == "estilo" else min(.95, max(.2, fuerza or .7)),
                        image_number=max(1, min(4, int(p.get("cantidad") or 1))) if tec == "variar" else 1)
        out = [cv2.resize(abrir(x), (W, H), interpolation=cv2.INTER_LANCZOS4) for x in m.generar(tarea, n)]
        return [fundir(img, x, zona) if parcial else x for x in out]
    # fondo, eliminar, cambiar y añadir: relleno con máscara
    nuevo = tec in ("fondo", "anadir", "eliminar")
    tarea = m.tarea(pos, neg, input_image_checkbox=True, current_tab="inpaint", inpaint_input_image={"image": img, "mask": np.dstack([zona] * 3)},
                    inpaint_strength=min(1.0, max(.1, fuerza)) if p.get("forzada") else 1.0 if nuevo and not (tec == "fondo" and 0 < fuerza < .9) else min(1.0, max(.3, fuerza or .8)),
                    inpaint_respective_field=1.0 if tec == "fondo" else .618, image_number=max(1, min(4, int(p.get("cantidad") or 1))) if p.get("mascara") else 1)
    out = [abrir(x) for x in m.generar(tarea, n)]
    return [fundir(img, r if r.shape == img.shape else cv2.resize(r, (W, H)), zona) for r in out]


def vigilar(pid):
    """Espera a que termine ese proceso. No se usa stdin: una lectura pendiente bloquea la carga de bibliotecas en Windows."""
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)  # solo permiso para esperar
        if h:
            k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
    else:
        while os.getppid() == pid:
            time.sleep(2)
    os._exit(3)


def principal():
    t = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    if t.get("vigila"):   # si ULTRON se cierra o se cae, este proceso no se queda ocupando la memoria
        import threading
        threading.Thread(target=vigilar, args=(int(t["vigila"]),), daemon=True).start()
    ini, dir_, hecho = time.time(), Path(t["carpeta"]), []

    def motor():
        if not hecho:
            decir(tipo="avance", paso=1, pct=0, texto="Cargando Fooocus")
            hecho.append(Motor(t))
        return hecho[0]
    img = abrir(t["entrada"])
    antes = img
    if t.get("solo_preparar"):   # deja una copia normalizada para verla y para la IA
        guardar(img, dir_ / t["salida"], dir_ / t["vista"])
        return decir(tipo="hecho", archivos=[t["salida"]], ancho=img.shape[1], alto=img.shape[0], segundos=round(time.time() - ini, 1))
    import numpy as np
    salen, tocado = [img], np.zeros(img.shape[:2], np.uint8)
    for n, p in enumerate(t["pasos"], 1):
        salen = ejecutar(motor, salen[0], p, n, t)
        tocado = np.maximum(tocado, p["_zona"]) if tocado is not None and salen[0].shape == img.shape else None
    # comprobado, no supuesto: fuera de lo editado, ¿son exactamente los mismos píxeles?
    fuera = None if tocado is None or tocado.all() else tocado == 0
    intacto = None if fuera is None else all(bool((x[fuera] == antes[fuera]).all()) for x in salen)
    out = []
    for i, r in enumerate(salen):
        if r.std() < 1.5:
            raise RuntimeError("el resultado salió liso, de un solo color")
        if r.shape == antes.shape and not np.any(np.abs(r.astype(int) - antes) > 2):
            raise RuntimeError("el resultado salió igual que la imagen de partida")
        nombre = f"{t['salida']}{'' if i == 0 else '_' + chr(97 + i)}"
        guardar(r, dir_ / f"{nombre}.png", dir_ / f"{nombre}_vista.jpg")
        out.append(nombre)
    vram = 0
    if hecho:
        import torch
        vram = round(torch.cuda.max_memory_allocated() / 2 ** 30, 1) if torch.cuda.is_available() else 0
    decir(tipo="hecho", archivos=out, ancho=int(salen[0].shape[1]), alto=int(salen[0].shape[0]), segundos=round(time.time() - ini, 1), vram_max=vram, version=hecho[0].version if hecho else "", intacto=intacto)


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    try:
        principal()
        cod = 0
    except Exception as e:
        import traceback
        traceback.print_exc()
        decir(tipo="error", texto=str(e)[:300] or type(e).__name__)
        cod = 1
    sys.stdout.flush()
    os._exit(cod)   # los hilos de Fooocus no terminan solos
