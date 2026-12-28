"""Ordenar carpetas: mueve los archivos sueltos a subcarpetas por tipo. Nunca borra, reemplaza ni toca carpetas, y se puede deshacer."""
import contextlib, time
from pathlib import Path
from .base import LOCK, load, plain, save

TIPOS = {
    "Imágenes": "jpg jpeg jfif png gif webp bmp heic tif tiff svg avif",
    "Videos": "mp4 mkv mov avi webm wmv m4v",
    "Música": "mp3 wav flac m4a ogg aac opus wma",
    "Documentos": "pdf doc docx xls xlsx ppt pptx odt ods odp txt csv rtf epub",
    "Comprimidos": "zip rar 7z tar gz",
    "Instaladores": "exe msi msix appx apk",
    "Roblox y 3D": "rbxl rbxlx rbxm rbxmx fbx stl glb 3mf",
}
# Lo que no está en la lista se queda donde está. A propósito faltan .blend, .obj, .gltf y .html: suelen depender de archivos vecinos.
DESTINO = {e: c for c, es in TIPOS.items() for e in es.split()}
PROPIA = {"Pictures": "Imágenes", "Videos": "Videos", "Music": "Música", "Documents": "Documentos"}
IGUALES = {"Música": ("musica", "audio"), "Imágenes": ("imagenes", "fotos"), "Instaladores": ("instaladores", "programas")}
PRINCIPALES = ("Downloads", "Desktop", "Documents")
NOMBRES = {"Downloads": "Descargas", "Desktop": "Escritorio", "Documents": "Documentos", "Pictures": "Imágenes", "Music": "Música"}
MARCAS = {".git", "package.json", "node_modules", "requirements.txt", "pyproject.toml", "cargo.toml", "cmakelists.txt", "default.project.json"}
REGISTRO = "carpetas_ordenadas.json"


def _elegir(nombre):
    from .herramientas import CARPETAS, buscar_carpeta
    if plain(nombre) in ("mis carpetas", "carpetas", "todas mis carpetas", "todo"):
        return [Path.home() / c for c in PRINCIPALES if (Path.home() / c).is_dir()]
    c = buscar_carpeta(nombre)
    if not c or not c.is_dir():
        raise LookupError(f"no encuentro la carpeta {nombre}.")
    return [c]


def _principal(c):
    return c.parent == Path.home()


def _suelto(f, ahora):
    try:
        s = f.lstat()
        return f.is_file() and not f.is_symlink() and not getattr(s, "st_file_attributes", 0) & 6 and not f.name.startswith((".", "~$")) \
            and ahora - max(s.st_mtime, s.st_ctime) > 60  # oculto o de sistema, o todavía descargándose
    except OSError:
        return False


def planear(carpeta):
    """[(origen, categoría)] sin mover nada."""
    hijos = list(carpeta.iterdir())
    nombres = {h.name.lower() for h in hijos}
    con_dll = any(n.endswith(".dll") for n in nombres)
    if not _principal(carpeta) and (con_dll or nombres & MARCAS or any(n.endswith((".sln", ".uproject")) for n in nombres)):
        raise ValueError(f"la carpeta {carpeta.name} parece un proyecto o un programa; si la ordeno podría dejar de funcionar.")
    ahora, plan = time.time(), []
    ya = {plain(h.name): h.name for h in hijos if h.is_dir()}  # si ya usas «Imagenes» o «Audio», no crea otra parecida
    for f in sorted(hijos):
        c = DESTINO.get(f.suffix.lower().lstrip("."))
        if not c or c in (carpeta.name, PROPIA.get(carpeta.name) if _principal(carpeta) else None) or c == "Instaladores" and con_dll:
            continue
        c = next((ya[n] for n in IGUALES.get(c, (plain(c),)) if n in ya), c)
        if _suelto(f, ahora) and not (carpeta / c).is_file():
            plan.append((f, c))
    return plan


def _libre(p):
    n, q = 1, p
    while q.exists():
        q = p.with_name(f"{p.stem} ({n}){p.suffix}")
        n += 1
    return q


def _titulo(c):
    return NOMBRES.get(c.name, c.name) if _principal(c) else str(c.relative_to(Path.home()) if c.is_relative_to(Path.home()) else c)


def pregunta(nombre):
    """Vista previa para confirmar; None si no hay nada que mover."""
    partes = []
    for c in _elegir(nombre):
        cuenta = {}
        for _, t in planear(c):
            cuenta[t] = cuenta.get(t, 0) + 1
        if cuenta:
            partes.append(f"{_titulo(c)}: " + ", ".join(f"{n} a {t}" for t, n in sorted(cuenta.items(), key=lambda x: -x[1])))
    return f"Moveré archivos sueltos a subcarpetas. {'. '.join(partes)}. No borro nada y puedes deshacerlo. ¿Lo hago?" if partes else None


def ordenar(name):
    movidos, creadas, fallos = [], [], 0
    with LOCK:
        lote = {"ts": time.time(), "movidos": movidos, "creadas": creadas}
        lotes = [*load(REGISTRO, []), lote][-20:]
        try:
            for c in _elegir(name):
                for f, t in planear(c):
                    d = c / t
                    try:
                        if not d.exists():
                            d.mkdir()
                            creadas.append(str(d))
                        q = _libre(d / f.name)
                        movidos.append([str(f), str(q)])
                        save(REGISTRO, lotes)  # antes de mover: si se corta la luz, se puede deshacer igual
                        f.rename(q)
                    except OSError:  # abierto en otro programa o sin permiso
                        if movidos and movidos[-1][0] == str(f):
                            movidos.pop()
                        fallos += 1
        finally:
            if movidos:
                save(REGISTRO, lotes)
            else:
                for d in creadas:
                    with contextlib.suppress(OSError):
                        Path(d).rmdir()
                if fallos:
                    save(REGISTRO, lotes[:-1])
    if not movidos and not fallos:
        return "No hay archivos sueltos que ordenar."
    n = len(movidos)
    return f"Listo: ordené {n} archivo{'s' * (n != 1)}." + (f" {fallos} no se pudieron mover, quizá están abiertos." if fallos else "") \
        + (" Di «deshaz el orden» para dejarlo como estaba." if n else "")


def deshacer():
    """Devuelve a su sitio lo último que se ordenó. No pisa nada y solo quita las subcarpetas que creó y quedaron vacías."""
    with LOCK:
        lotes = load(REGISTRO, [])
        if not lotes:
            return "No hay nada que deshacer."
        lote, quedan, n = lotes[-1], [], 0
        for origen, actual in reversed(lote["movidos"]):
            o, a = Path(origen), Path(actual)
            if not a.exists():
                continue  # lo moviste o borraste tú después
            try:
                if o.exists():
                    raise FileExistsError
                a.rename(o)
                n += 1
            except OSError:
                quedan.insert(0, [origen, actual])
        for d in lote["creadas"]:
            with contextlib.suppress(OSError):
                Path(d).rmdir()  # falla, a propósito, si queda algo dentro
        save(REGISTRO, [*lotes[:-1], {**lote, "movidos": quedan}] if quedan else lotes[:-1])
    return f"Devolví {n} archivo{'s' * (n != 1)} a su sitio." + (f" {len(quedan)} no se pudieron devolver: están abiertos o ya hay otro con ese nombre." if quedan else "")
