"""Automejora: analiza el código, propone un parche, lo prueba en una copia y lo instala solo si el usuario lo autoriza. Siempre se puede deshacer.

Lo que decide permisos, confirmaciones, claves y esta misma puerta no se puede tocar desde aquí: solo a mano.
"""
import ast, builtins, difflib, hashlib, json, os, re, shutil, subprocess, sys, symtable, tempfile, threading, time
from pathlib import Path
from . import avisos, bus, memoria, proveedores as prov
from .base import BASE, DATA, LOCK, WIN, config, load, save

# Lista de lo permitido, no de lo prohibido: un archivo nuevo queda protegido hasta que alguien lo añada a mano.
EDITABLES = ("ultron/frases.py", "ultron/orden.py", "ultron/tv.py", "ultron/voz.py", "ultron/diagnostico.py", "ultron/contexto.py", "ultron/hud.py", "interfaz/estilo.css", "interfaz/mando.css")
# Un parche no puede introducir nada de esto si el archivo no lo usaba ya.
DELICADO = {"eval", "exec", "compile", "__import__", "importlib", "globals", "getattr", "vars", "setattr", "delattr", "open", "input", "subprocess", "ctypes", "socket", "shutil", "pickle", "winreg", "os", "sys", "urllib", "requests",
            "set_config", "save", "CATALOGO", "PENDIENTES", "solo_usuario", "confirmar", "confirmado", "ejecutar", "seguridad", "parada", "turbo", "permiso", "permisos", "mejora", "write_text", "write_bytes", "unlink",
            "rmtree", "remove", "rename", "replace_file", "system", "popen", "startfile", "Popen", "run", "__builtins__", "__dict__", "__class__", "__globals__", "__subclasses__"}
COPIAR = ("tron.py", "ultron", "interfaz", "pruebas", "modulos")
TRABAJO = {"id": None, "fase": ""}
_uno = threading.Lock()


def preparar():
    with memoria.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS mejoras(id INTEGER PRIMARY KEY, creada REAL, actualizada REAL, archivo TEXT, objetivo TEXT, motivo TEXT DEFAULT '', estado TEXT, original TEXT DEFAULT '',
                     nuevo TEXT DEFAULT '', diff TEXT DEFAULT '', antes TEXT DEFAULT '{}', despues TEXT DEFAULT '{}', error TEXT DEFAULT '', proveedor TEXT DEFAULT '')""")
        c.execute("UPDATE mejoras SET estado='falló', error='ULTRON se cerró a mitad. Repítela.' WHERE estado='escribiendo'")
        c.execute("UPDATE mejoras SET estado='propuesta', error='ULTRON se cerró durante las pruebas. Pruébala de nuevo.' WHERE estado='probando'")


def ver(id):
    with memoria.db() as c:
        f = c.execute("SELECT * FROM mejoras WHERE id=?", (int(id),)).fetchone()
    if not f:
        raise ValueError("Esa mejora no existe.")
    return {**dict(f), "antes": json.loads(f["antes"]), "despues": json.loads(f["despues"])}


def listar(n=30):
    with memoria.db() as c:
        ids = [f["id"] for f in c.execute("SELECT id FROM mejoras ORDER BY id DESC LIMIT ?", (n,))]
    return [{k: v for k, v in ver(i).items() if k not in ("original", "nuevo")} for i in ids]


def _cambiar(id, detalle, **c):
    c["actualizada"] = time.time()
    c = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v for k, v in c.items()}
    with memoria.db() as d:
        d.execute(f"UPDATE mejoras SET {','.join(k + '=?' for k in c)} WHERE id=?", (*c.values(), id))
    m = ver(id)
    bus.publicar("agentes", "mejora", {"mejora": id, "titulo": m["objetivo"][:80], "a": m["estado"], "detalle": detalle[:400]}, "baja", f"mejora:{id}")


# ---------- análisis sin IA ----------
def _nombres_sin_definir(texto, archivo):
    """Nombres globales que se usan y nadie define: el fallo que solo aparece al llegar a esa línea."""
    raiz = symtable.symtable(texto, archivo, "exec")
    hay = {s.get_name() for s in raiz.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()} | set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__"}
    usados, pila = set(), [raiz]
    while pila:
        t = pila.pop()
        pila += t.get_children()
        for s in t.get_symbols():
            if s.is_declared_global() and s.is_assigned():
                hay.add(s.get_name())
            if s.is_referenced() and (s.is_global() or t is raiz and not s.is_assigned()):
                usados.add(s.get_name())
    return {n for n in usados - hay if not n.startswith("__")}


def analizar_texto(texto, archivo):
    out = []

    def nota(linea, gravedad, que):
        out.append({"archivo": archivo, "linea": linea, "gravedad": gravedad, "texto": que})
    try:
        arbol = ast.parse(texto)
        sueltos = _nombres_sin_definir(texto, archivo)
    except SyntaxError as e:
        nota(e.lineno or 0, "alta", f"error de sintaxis: {e.msg}")
        return out
    usados = {n.id for n in ast.walk(arbol) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(arbol) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    for n in ast.walk(arbol):
        if isinstance(n, ast.Name) and n.id in sueltos:
            nota(n.lineno, "alta", f"usa «{n.id}», que no está definido")
            sueltos.discard(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if (largo := n.end_lineno - n.lineno) > 90:
                nota(n.lineno, "baja", f"«{n.name}» tiene {largo} líneas; convendría dividirla")
            if any(isinstance(d, (ast.List, ast.Dict, ast.Set)) for d in n.args.defaults):
                nota(n.lineno, "media", f"«{n.name}» comparte un valor por defecto modificable")
        elif isinstance(n, ast.ExceptHandler) and n.type is None:
            nota(n.lineno, "media", "captura cualquier error, también el cierre del programa")
    if not archivo.endswith("__init__.py"):
        for n in arbol.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    if (nombre := (a.asname or a.name).split(".")[0]) not in usados and nombre not in texto.replace(ast.get_source_segment(texto, n) or "", "", 1):
                        nota(n.lineno, "baja", f"importa «{nombre}» y no lo usa")
    return out


def analizar(base=None):
    base = Path(base or BASE)
    out = []
    for f in [base / "tron.py", *sorted((base / "ultron").glob("*.py"))]:
        out += analizar_texto(f.read_text(encoding="utf-8"), f.relative_to(base).as_posix())
    return sorted(out, key=lambda x: ("alta", "media", "baja").index(x["gravedad"]))


def fallos_repetidos(dias=7):
    """Qué falla en el uso real, agrupado."""
    with memoria.db() as c:
        return [dict(f) for f in c.execute("""SELECT herramienta, resultado texto, COUNT(*) veces, MAX(ts) ultima FROM acciones WHERE estado='falló' AND ts>?
                GROUP BY herramienta, substr(resultado,1,60) ORDER BY veces DESC LIMIT 12""", (time.time() - dias * 86400,))]


def texto_analisis():
    h, f = analizar(), fallos_repetidos()
    return "\n".join([f"{len(h)} observaciones en el código."] + [f"[{x['gravedad']}] {x['archivo']}:{x['linea']} {x['texto']}" for x in h[:40]]
                     + ["Fallos repetidos en los últimos 7 días:"] + ([f"{x['veces']} veces, {x['herramienta']}: {x['texto'][:160]}" for x in f] or ["ninguno"]))


# ---------- propuesta ----------
def _palabras(arbol):
    return {n.id for n in ast.walk(arbol) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(arbol) if isinstance(n, ast.Attribute)} \
        | {k.arg for n in ast.walk(arbol) if isinstance(n, ast.Call) for k in n.keywords if k.arg} | {a.name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} \
        | {n.module.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}


def _llamadas(arbol):
    """Cuántas veces se usa cada cosa delicada, para que un archivo que ya la usa no abra la puerta a más."""
    c = {}
    for n in ast.walk(arbol):
        k = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else None
        if k in DELICADO:
            c[k] = c.get(k, 0) + 1
    return c


def revisar(archivo, antes, nuevo):
    """Filtro del parche. No es una caja cerrada: por eso además hace falta que el usuario lo lea y lo autorice."""
    if archivo not in EDITABLES:
        raise ValueError(f"{archivo} está protegido: ULTRON no puede cambiarlo por su cuenta.")
    if nuevo == antes:
        raise ValueError("el parche no cambia nada")
    if len(nuevo) < len(antes) * .7:
        raise ValueError("el parche borra demasiado código")
    if archivo.endswith(".css"):
        if re.search(r"@import|url\(\s*['\"]?\s*(?:https?:|//)|expression\(", nuevo, re.I):
            raise ValueError("el estilo no puede cargar nada de internet")
        return
    try:
        a, b = ast.parse(antes), ast.parse(nuevo)
    except SyntaxError as e:
        raise ValueError(f"error de sintaxis en la línea {e.lineno}: {e.msg}")
    ca, cb = _llamadas(a), _llamadas(b)
    if mas := sorted({k for k in cb if cb[k] > ca.get(k, 0)} | ((_palabras(b) - _palabras(a)) & DELICADO)):
        raise ValueError(f"el parche añade usos delicados: {', '.join(mas)}")
    if perdidas := sorted({n.name for n in a.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))} - {n.name for n in b.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}):
        raise ValueError(f"el parche elimina funciones: {', '.join(perdidas)}")
    graves = {x["texto"] for x in analizar_texto(nuevo, archivo) if x["gravedad"] == "alta"} - {x["texto"] for x in analizar_texto(antes, archivo)}
    if graves:
        raise ValueError("; ".join(sorted(graves)))


def aplicar_cambios(texto, respuesta):
    """El modelo devuelve trozos a sustituir. Cada uno debe aparecer una sola vez, como en un parche de verdad."""
    bloques = re.findall(r"<<<<<<< BUSCAR\r?\n(.*?)\r?\n=======\r?\n(.*?)\r?\n?>>>>>>> CAMBIAR", respuesta, re.S)
    if not bloques:
        raise ValueError("no hay ningún bloque BUSCAR/CAMBIAR")
    for viejo, nuevo in bloques:
        if texto.count(viejo) != 1:
            raise ValueError(f"este texto aparece {texto.count(viejo)} veces y debe ser único: {viejo[:120]!r}")
        texto = texto.replace(viejo, nuevo)
    return texto


def _fuente(archivo):
    """bytes a texto sin alterar los finales de línea."""
    return (BASE / archivo).read_bytes().decode("utf-8")


def proponer(archivo, objetivo):
    archivo, objetivo = str(archivo).replace("\\", "/").strip(), str(objetivo).strip()[:1500]
    if archivo not in EDITABLES:
        raise ValueError(f"No puedo cambiar {archivo or 'ese archivo'}. Los que admiten mejoras son: {', '.join(EDITABLES)}.")
    if not objetivo:
        raise ValueError("Falta decir qué mejorar.")
    with memoria.db() as c:
        id = c.execute("INSERT INTO mejoras(creada,archivo,objetivo,estado) VALUES(?,?,?,'escribiendo')", (time.time(), archivo, objetivo)).lastrowid
    _cambiar(id, "La IA está escribiendo la propuesta.")
    threading.Thread(target=_escribir, args=(id,), daemon=True).start()
    return f"Preparo la mejora {id} para {archivo}. No cambia nada hasta que la pruebes y la autorices."


def _escribir(id):
    m = ver(id)
    try:
        antes = _fuente(m["archivo"])
        sistema = ("Mejoras un archivo de un programa en Python 3.13 que funciona. Haz el cambio mínimo que cumpla lo pedido, conserva el estilo y no elimines funciones. No añadas dependencias, red, archivos ni procesos.\n"
                   "Empieza con una frase que diga qué cambias y por qué. Después, uno o más bloques con este formato exacto, copiando el texto original letra por letra y con líneas suficientes para que sea único:\n"
                   "<<<<<<< BUSCAR\ntexto original\n=======\ntexto nuevo\n>>>>>>> CAMBIAR")
        charla = [{"rol": "user", "texto": f"Lo pedido: {m['objetivo']}\n\nArchivo {m['archivo']}:\n{antes}"}]
        lista = prov.candidatos(len(sistema) + len(charla[0]["texto"]))
        if not lista:
            raise ValueError("no hay una IA disponible ahora")
        for intento in range(3):
            r = prov.pedir(lista[0], sistema, charla, origen="automejora", salida=4000)
            try:
                nuevo = aplicar_cambios(antes, r["texto"])
                revisar(m["archivo"], antes, nuevo)
                break
            except ValueError as e:
                if intento == 2:
                    raise
                charla += [{"rol": "assistant", "texto": r["texto"][:6000] or "(vacío)"}, {"rol": "user", "texto": f"No es válido: {e}. Escribe de nuevo todos los bloques."}]
        diff = "".join(difflib.unified_diff(antes.splitlines(True), nuevo.splitlines(True), "antes/" + m["archivo"], "después/" + m["archivo"], n=2))
        _cambiar(id, "Propuesta lista para revisar.", estado="propuesta", original=antes, nuevo=nuevo, diff=diff, motivo=r["texto"].split("<<<<<<<")[0].strip()[:600], proveedor=lista[0], error="")
        avisos.avisar("Propuesta de mejora lista", m["objetivo"][:100], "normal", "agentes")
    except (prov.Fallo, ValueError, OSError) as e:
        _cambiar(id, f"No se pudo: {e}", estado="falló", error=str(e))


# ---------- pruebas en una copia ----------
def _copiar(destino):
    for n in COPIAR:
        o = BASE / n
        if o.is_dir():
            shutil.copytree(o, destino / n, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "datos", "firma.jks", "build"))
        elif o.is_file():
            shutil.copy2(o, destino / n)


def _matar(p):
    import psutil
    try:
        hijos = psutil.Process(p.pid).children(recursive=True)
    except psutil.Error:
        hijos = []
    for x in [*hijos, p]:
        try:
            x.kill()
        except (psutil.Error, OSError):
            pass


def pruebas(raiz, limite=240):
    """Todas las pruebas de una copia, con datos temporales y sin las claves del usuario."""
    if not (raiz / "pruebas" / "test_tron.py").is_file():
        raise ValueError("faltan las pruebas en esta instalación")
    entorno = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|^TRON_|^ULTRON_", k, re.I)}
    ini = time.time()
    with tempfile.TemporaryFile() as salida:
        p = subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(raiz / "pruebas" / "test_tron.py")], cwd=raiz, env=entorno, stdin=subprocess.DEVNULL, stdout=salida, stderr=salida, creationflags=0x08000000 if WIN else 0)
        try:
            p.wait(limite)
            fin = ""
        except subprocess.TimeoutExpired:
            fin = f"pasaron de {limite} segundos"
        finally:
            _matar(p)
        salida.seek(0)
        t = salida.read().decode("utf-8", "replace")
    n = re.search(r"^Ran (\d+) tests?", t, re.M)
    fallan = sorted(set(re.findall(r"^(?:FAIL|ERROR): (\S+)", t, re.M)))
    return {"total": int(n[1]) if n else 0, "fallan": fallan, "ok": bool(n) and p.returncode == 0 and not fin, "segundos": round(time.time() - ini, 1), "error": fin or ("" if n else t[-600:])}


def _en_copia(cambio=None):
    with tempfile.TemporaryDirectory(prefix="ultron_mejora_", ignore_cleanup_errors=True) as d:
        d = Path(d)
        _copiar(d)
        if cambio:
            (d / cambio[0]).write_bytes(cambio[1].encode("utf-8"))
        r = pruebas(d)
        return {**r, "observaciones": len(analizar(d))}


def probar(id):
    m = ver(id)
    if m["estado"] not in ("propuesta", "probada", "no pasó"):
        raise ValueError(f"No se puede probar: está {m['estado']}.")
    if _fuente(m["archivo"]) != m["original"]:
        raise ValueError("El archivo cambió desde que se escribió la propuesta. Pide una nueva.")
    revisar(m["archivo"], m["original"], m["nuevo"])
    if not _uno.acquire(blocking=False):
        raise ValueError("Ya hay unas pruebas en marcha.")
    _cambiar(id, "Pruebas en una copia, antes y después.", estado="probando", error="")

    def tarea():
        try:
            antes = _en_copia()
            despues = _en_copia((m["archivo"], m["nuevo"]))
            nuevos = sorted(set(despues["fallan"]) - set(antes["fallan"]))
            bien = not despues["error"] and not nuevos and despues["total"] >= antes["total"] > 0
            _cambiar(id, f"Antes: {antes['total'] - len(antes['fallan'])} de {antes['total']} pruebas. Después: {despues['total'] - len(despues['fallan'])} de {despues['total']}.", estado="probada" if bien else "no pasó",
                     antes=antes, despues=despues, error="" if bien else (despues["error"] or f"fallan pruebas que antes pasaban: {', '.join(nuevos)}" or "faltan pruebas"))
            avisos.avisar("Mejora probada" if bien else "La mejora no pasó las pruebas", m["objetivo"][:100], "normal", "agentes")
        except Exception as e:
            _cambiar(id, f"No se pudo probar: {e}", estado="propuesta", error=str(e))
        finally:
            _uno.release()
    threading.Thread(target=tarea, daemon=True).start()
    return f"Pruebo la mejora {id} en una copia. Tarda uno o dos minutos."


def revision():
    """Comprobación de ULTRON sin cambiar nada, para el informe del turno de noche."""
    if not _uno.acquire(blocking=False):
        return "No se hizo: había otras pruebas en marcha."
    try:
        r = _en_copia()
        a = analizar()
        t = f"{r['total'] - len(r['fallan'])} de {r['total']} pruebas correctas en {r['segundos']} s." + (f" Fallan: {', '.join(r['fallan'])}." if r["fallan"] else "") + (f" {r['error']}" if r["error"] else "")
        t += f" Análisis: {sum(x['gravedad'] == 'alta' for x in a)} problemas graves y {len(a)} observaciones."
        bus.publicar("agentes", "prueba", {"detalle": t, "a": "correctas" if r["ok"] else "con fallos"}, "baja")
        return t
    except (OSError, ValueError) as e:
        return f"No se pudo hacer: {e}"
    finally:
        _uno.release()


# ---------- instalar y deshacer ----------
def _carpeta(id):
    return DATA / "mejoras" / str(id)


def _apuntar(linea):
    f = DATA / "mejoras" / "CAMBIOS.md"
    f.parent.mkdir(exist_ok=True)
    with open(f, "a", encoding="utf-8") as r:
        r.write(f"- {time.strftime('%d/%m/%Y %H:%M')} {linea}\n")


def _poner(archivo, texto):
    f = BASE / archivo
    tmp = f.with_name(f.name + ".nuevo")
    tmp.write_bytes(texto.encode("utf-8"))
    tmp.replace(f)


def aplicar(id):
    m = ver(id)
    if m["estado"] != "probada":
        raise ValueError(f"Solo se instala una mejora que pasó las pruebas. Esta está {m['estado']}.")
    with LOCK:
        if _fuente(m["archivo"]) != m["original"]:
            raise ValueError("El archivo cambió desde que se probó. Pide una propuesta nueva.")
        if load("mejora_activa.json", {}):
            raise ValueError("Hay otra mejora esperando a comprobarse. Reinicia ULTRON primero.")
        revisar(m["archivo"], m["original"], m["nuevo"])
        c = _carpeta(id)
        c.mkdir(parents=True, exist_ok=True)
        (c / "antes").write_bytes(m["original"].encode("utf-8"))
        (c / "cambio.patch").write_text(m["diff"], encoding="utf-8")
        # tron.py lo lee antes que nada: si ULTRON no arranca bien dos veces, vuelve solo a la versión anterior
        save("mejora_activa.json", {"id": id, "archivo": m["archivo"], "respaldo": str(c / "antes"), "huella": hashlib.sha256(m["nuevo"].encode()).hexdigest(), "arranques": 0})
        _poner(m["archivo"], m["nuevo"])
    _cambiar(id, "Instalada. Se usará al reiniciar el núcleo.", estado="instalada")
    _apuntar(f"Mejora {id} instalada en {m['archivo']}: {m['objetivo']}")
    return f"Instalé la mejora {id}. Reinicia el núcleo para usarla. Puedes deshacerla cuando quieras."


def revertir(id):
    m = ver(id)
    if m["estado"] != "instalada":
        raise ValueError(f"No hay nada que deshacer: está {m['estado']}.")
    with LOCK:
        if _fuente(m["archivo"]) != m["nuevo"]:
            raise ValueError("El archivo cambió después de instalarla. Deshaz antes las mejoras posteriores.")
        _poner(m["archivo"], m["original"])
        save("mejora_activa.json", {})
    _cambiar(id, "Deshecha: volvió la versión anterior.", estado="deshecha")
    _apuntar(f"Mejora {id} deshecha en {m['archivo']}.")
    return f"Deshice la mejora {id}. Reinicia el núcleo para volver a la versión anterior."


def descartar(id):
    m = ver(id)
    if m["estado"] not in ("propuesta", "probada", "no pasó", "falló"):
        raise ValueError(f"No se puede descartar: está {m['estado']}.")
    _cambiar(id, "La descartaste.", estado="descartada")
    return f"Descarté la mejora {id}."


def al_arrancar():
    """Confirma la mejora cuando ULTRON lleva un minuto funcionando, y cuenta la vuelta atrás automática si la hubo."""
    preparar()
    if (x := load("mejora_revertida.json", {})) and x.get("id"):
        _cambiar(x["id"], "ULTRON no arrancaba bien y volvió solo a la versión anterior.", estado="deshecha", error="ULTRON no arrancaba bien con ella.")
        _apuntar(f"Mejora {x['id']} deshecha sola: ULTRON no arrancaba bien.")
        avisos.avisar("Deshice una mejora que no funcionaba", "ULTRON volvió a la versión anterior.", "alta", "agentes")
        save("mejora_revertida.json", {})

    def confirmar():
        if load("mejora_activa.json", {}):
            save("mejora_activa.json", {})
    t = threading.Timer(60, confirmar)
    t.daemon = True
    t.start()
