"""Modelos 3D: la IA local escribe un script de Blender, ULTRON lo revisa y Blender lo construye en segundo plano."""
import ast, base64, datetime, glob, os, re, subprocess, threading, time
from . import avisos, local, memoria

PERMITIDOS = {"bpy", "bmesh", "math", "mathutils", "random"}
PROHIBIDOS = {"open", "exec", "eval", "compile", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input", "breakpoint", "help", "exit", "quit", "memoryview"}
OPS = {"mesh", "object", "curve", "transform", "material", "surface", "geometry", "uv"}
# puertas a archivos, a otros programas o a código que se ejecuta después
ATRIBUTOS = {"app", "utils", "libraries", "texts", "handlers", "driver_add", "driver_namespace", "expression", "filepath", "filepath_raw", "directory", "load", "save",
             "save_render", "write", "open", "preferences", "register_class", "msgbus", "window_manager", "execfile", "as_module", "from_string", "path_resolve"}
TRABAJO = {"id": 0, "idea": "", "fase": "", "ok": None, "texto": "", "base": "", "cancelar": None, "proc": None}
_turno = threading.Lock()

SISTEMA = """Eres un experto modelador 3D que escribe Python para Blender 5.3 (bpy).
Devuelve UN solo bloque ```python completo que construya el objeto pedido.
Reglas: la escena ya esta vacia; importa solo bpy, bmesh, math, mathutils, random;
no guardes, exportes, renderices ni crees camaras o luces; Z es arriba y el objeto se
apoya en z=0; usa metros; todas las piezas deben tocarse y tener proporciones creibles;
usa biseles y varios materiales Principled BSDF con colores; nombra las piezas.
Prefiere bpy.data y bmesh; de bpy.ops usa solo mesh, object, curve, transform o material,
escrito siempre completo (bpy.ops.mesh...)."""

FINAL = r'''
import bpy, math, mathutils
objs = [o for o in bpy.context.scene.objects if o.type in {"MESH", "CURVE", "SURFACE", "META", "FONT"}]
assert objs, "El script no creo ningun objeto"
bpy.context.view_layer.update()
pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
cen = (lo + hi) / 2; r = max((hi - lo).length / 2, 0.01)
bpy.ops.wm.save_as_mainfile(filepath=SALIDA + ".blend")
bpy.ops.export_scene.gltf(filepath=SALIDA + ".glb", export_format="GLB", export_apply=True)
s = bpy.context.scene
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); s.collection.objects.link(cam)
d = mathutils.Vector((1, -1.4, 0.8)).normalized()
cam.location = cen + d * r * 3.4
cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
cam.data.clip_start = r / 100; cam.data.clip_end = r * 100; s.camera = cam
s.render.engine = "BLENDER_WORKBENCH"
s.display.shading.light = "STUDIO"; s.display.shading.color_type = "MATERIAL"
s.display.shading.show_cavity = True; s.display.shading.show_shadows = True
for m in bpy.data.materials:
    if m.node_tree:
        for n in m.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                m.diffuse_color = n.inputs["Base Color"].default_value
s.render.resolution_x = s.render.resolution_y = 900
s.render.filepath = SALIDA + ".png"; bpy.ops.render.render(write_still=True)
'''


def revisar(codigo):
    """Rechaza lo que toque archivos, el sistema o la red. Es un filtro estricto, no una caja cerrada: por eso además se pide confirmación."""
    arbol, bmesh = ast.parse(codigo), {"bmesh"}
    for n in ast.walk(arbol):
        if isinstance(n, (ast.Match, ast.Global, ast.AsyncFunctionDef)):
            raise ValueError("usa solo if, for y funciones normales")
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name not in PERMITIDOS:
                    raise ValueError(f"import no permitido: {a.name}")
                if a.asname and a.name == "bmesh":
                    bmesh.add(a.asname)
        elif isinstance(n, ast.ImportFrom):
            if n.level or n.module not in PERMITIDOS - {"bpy"} or any(a.name.startswith("_") or a.name == "*" for a in n.names):
                raise ValueError(f"import no permitido: from {n.module}")
    for n in ast.walk(arbol):
        if isinstance(n, ast.Name) and (n.id in PROHIBIDOS or n.id.startswith("__")):
            raise ValueError(f"función no permitida: {n.id}")
        if isinstance(n, ast.keyword) and n.arg in ATRIBUTOS:
            raise ValueError(f"argumento no permitido: {n.arg}")
        if isinstance(n, ast.Attribute) and (n.attr.startswith("_") or n.attr in ATRIBUTOS):
            raise ValueError(f"atributo no permitido: {n.attr}")
    # «ops» solo escrito entero: bpy.ops.mesh..., nunca guardado en una variable
    buenos = {id(n.value) for n in ast.walk(arbol) if isinstance(n, ast.Attribute) and n.attr in OPS}
    for n in ast.walk(arbol):
        if isinstance(n, ast.Attribute) and n.attr == "ops" and id(n) not in buenos and not (isinstance(n.value, ast.Name) and n.value.id in bmesh):
            raise ValueError("operador no permitido: usa bpy.ops.mesh, object, curve, transform o material")


def blender():
    hay = sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe"))
    return hay[-1] if hay else ""


def salidas():
    p = local.carpeta() / "salidas"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _construir(codigo, base):
    py = base.with_suffix(".py")
    py.write_text("import bpy\nfor _o in list(bpy.data.objects): bpy.data.objects.remove(_o)\n" + codigo + f"\nSALIDA = {str(base)!r}\n" + FINAL, encoding="utf-8")
    p = TRABAJO["proc"] = subprocess.Popen([blender(), "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python-exit-code", "1", "--python", str(py)],
                                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0x08000000 if os.name == "nt" else 0)
    try:
        salida = p.communicate(timeout=300)[0].decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return "Blender tardó más de 5 minutos; simplifica el modelo"
    finally:
        TRABAJO["proc"] = None
    return "" if p.returncode == 0 and base.with_suffix(".glb").exists() else salida[-2500:] or "Blender falló"


def _trabajar(idea, base, cancelar):
    msgs, error = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": idea}], ""
    try:
        for intento in (1, 2, 3):
            TRABAJO["fase"] = "diseñando" if intento == 1 else f"corrigiendo, intento {intento} de 3"
            d = local.pedir("normal", {"messages": msgs, "max_tokens": 16000, "chat_template_kwargs": {"reasoning_effort": "low"}}, 1500)
            if cancelar.is_set():
                raise local.NoPuede("cancelado")
            resp = d["choices"][0]["message"].get("content") or ""
            codigo = max(re.findall(r"```(?:python)?\s*\n(.*?)```", resp, re.S), key=len, default="")
            try:
                if not codigo:
                    raise ValueError("no devolviste un bloque python completo")
                revisar(codigo)
                TRABAJO["fase"] = "construyendo en Blender"
                error = _construir(codigo, base)
            except (ValueError, SyntaxError) as e:
                error = str(e)
            if cancelar.is_set():
                raise local.NoPuede("cancelado")
            if not error:
                TRABAJO.update(ok=True, texto=f"Modelo 3D listo: {idea[:80]}")
                return
            memoria.registrar("modelar_3d", idea, "reintento", error[-300:], "sistema")
            msgs = msgs[:2] + [{"role": "assistant", "content": resp}, {"role": "user", "content": f"Fallo con:\n{error}\nDevuelve el script completo corregido."}]
        TRABAJO.update(ok=False, texto="No salió tras 3 intentos. Prueba a describirlo más simple.")
    except Exception as e:
        TRABAJO.update(ok=False, texto="Cancelé el modelo 3D." if cancelar.is_set() else f"No pude crear el modelo 3D: {e}")
    finally:
        TRABAJO["fase"], local.E["ocupada"], local.E["uso"] = "", "", time.time()
        memoria.registrar("modelar_3d", idea, "hecha" if TRABAJO["ok"] else "falló", TRABAJO["texto"], "sistema")
        if not cancelar.is_set():
            avisos.avisar("Modelo 3D listo" if TRABAJO["ok"] else "El modelo 3D no salió", idea[:100] if TRABAJO["ok"] else TRABAJO["texto"], "normal", "modelos-3d")
        _turno.release()


def modelar(idea):
    idea = idea.strip()[:600]
    if not idea:
        raise ValueError("dime qué quieres modelar.")
    if not blender():
        raise RuntimeError("no encuentro Blender instalado.")
    if not _turno.acquire(blocking=False):
        raise RuntimeError(f"todavía estoy con el modelo «{TRABAJO['idea'][:60]}».")
    ok, motivo = local.puede("normal")
    if not ok:
        _turno.release()
        raise RuntimeError("la IA local no está disponible: " + motivo)
    local.E["ocupada"] = "creando un modelo 3D"
    nombre = re.sub(r"[^a-z0-9]+", "_", idea.lower())[:40].strip("_") or "modelo"
    base, cancelar = salidas() / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{nombre}", threading.Event()
    TRABAJO.update(id=TRABAJO["id"] + 1, idea=idea, fase="encendiendo la IA", ok=None, texto="", base=str(base), cancelar=cancelar, inicio=time.time())
    threading.Thread(target=_trabajar, args=(idea, base, cancelar), daemon=True).start()
    return f"Empecé el modelo 3D de «{idea[:80]}». Tarda unos minutos; te aviso al terminar."


def cancelar():
    if not TRABAJO["fase"]:
        return "No hay ningún modelo 3D en marcha."
    TRABAJO["cancelar"].set()
    local.interrumpir()
    p = TRABAJO["proc"]
    if p:
        p.kill()
    return "Cancelo el modelo 3D."


def abrir(nombre=""):
    """Sin nombre abre la carpeta; con él, ese modelo en Blender."""
    if not nombre:
        os.startfile(salidas())
        return "Abrí la carpeta de tus modelos 3D."
    p = salidas() / (nombre + ".blend")
    if not re.fullmatch(r"[\w-]+", nombre) or not p.is_file():
        raise LookupError("no encuentro ese modelo.")
    subprocess.Popen([blender(), "--disable-autoexec", str(p)], creationflags=0x08000000 if os.name == "nt" else 0)
    return "Abrí el modelo en Blender."


def lista():
    hay = sorted(salidas().glob("*.glb"), reverse=True)[:8] if local.carpeta().is_dir() else []
    out = []
    for f in hay:
        png = f.with_suffix(".png")
        out.append({"nombre": f.stem, "titulo": re.sub(r"^\d{8}_\d{6}_", "", f.stem).replace("_", " "),
                    "imagen": "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode() if png.is_file() and png.stat().st_size < 3_000_000 else ""})
    return {"blender": bool(blender()), "trabajo": {k: TRABAJO[k] for k in ("id", "idea", "fase", "ok", "texto")}, "modelos": out}
