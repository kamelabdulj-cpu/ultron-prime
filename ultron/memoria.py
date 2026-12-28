"""Memoria permanente en SQLite: recuerdos, conversación, acciones y consumo."""
import contextlib, datetime as dt, re, sqlite3, time
from .base import DATA, LOCK, plain
from .seguridad import censurar, es_sensible

TIPOS = ("hecho", "preferencia", "proyecto", "decision", "tarea", "procedimiento")
VACIAS = set("a al algo como con cual cuando de del donde el ella en era eres es esta este esto fue ha hay la las le "
             "lo los me mi mis muy no nos o para pero por porque que quien se ser si sin sobre son su sus te tu tus un "
             "una uno y ya yo recuerdas recuerda sabes".split())
RUTA = DATA / "memoria.db"


@contextlib.contextmanager
def db():
    with LOCK:
        c = sqlite3.connect(RUTA, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()


def iniciar():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS recuerdos(id INTEGER PRIMARY KEY, tipo TEXT, texto TEXT, creado REAL, actualizado REAL);
        CREATE TABLE IF NOT EXISTS mensajes(id INTEGER PRIMARY KEY, ts REAL, rol TEXT, texto TEXT, proveedor TEXT);
        CREATE TABLE IF NOT EXISTS acciones(id INTEGER PRIMARY KEY, ts REAL, herramienta TEXT, detalle TEXT, estado TEXT, resultado TEXT, origen TEXT);
        CREATE TABLE IF NOT EXISTS uso(dia TEXT, proveedor TEXT, consultas INTEGER, entrada INTEGER, salida INTEGER, usd REAL, PRIMARY KEY(dia, proveedor));
        CREATE TABLE IF NOT EXISTS uso_origen(dia TEXT, origen TEXT, consultas INTEGER, tokens INTEGER, PRIMARY KEY(dia, origen));
        PRAGMA user_version=3;""")
    columnas("mensajes", {"canal": "TEXT DEFAULT ''"})


def columnas(tabla, nuevas):
    """Añade las que falten sin tocar los datos: una base de una versión anterior sigue sirviendo."""
    with db() as c:
        hay = {f["name"] for f in c.execute(f"PRAGMA table_info({tabla})")}
        for k, tipo in nuevas.items():
            if k not in hay:
                c.execute(f"ALTER TABLE {tabla} ADD COLUMN {k} {tipo}")


def raices(texto):
    # raíz de 5 letras: "programas", "programar" y "programación" coinciden
    return {p[:5] for p in re.findall(r"[a-z0-9]+", plain(texto)) if p not in VACIAS and len(p) > 1}


def recordar(texto, tipo="hecho"):
    texto = texto.strip()[:2000]
    if not texto:
        return "No hay nada que guardar."
    if es_sensible(texto):
        return "Eso parece una contraseña, clave o número de tarjeta. Por seguridad no lo guardo."
    tipo = tipo if tipo in TIPOS else "hecho"
    ahora, r = time.time(), raices(texto)
    with db() as c:
        for f in c.execute("SELECT * FROM recuerdos").fetchall():
            o = raices(f["texto"])
            # solo es duplicado si las palabras son las mismas; "café" y "té" no deben pisarse
            if plain(f["texto"]) == plain(texto) or (r and r == o):
                c.execute("UPDATE recuerdos SET texto=?, actualizado=? WHERE id=?", (texto, ahora, f["id"]))
                return "Ya lo sabía; lo he actualizado."
        c.execute("INSERT INTO recuerdos(tipo,texto,creado,actualizado) VALUES(?,?,?,?)", (tipo, texto, ahora, ahora))
    return "Lo recordaré."


def buscar(consulta, limite=6):
    q = raices(consulta)
    if not q:
        return []
    with db() as c:
        filas = [dict(f) for f in c.execute("SELECT * FROM recuerdos")]
    puntos = [(len(q & raices(f["texto"])) / len(q), f["actualizado"], f) for f in filas]
    return [f for p, _, f in sorted(puntos, key=lambda x: x[:2], reverse=True) if p > 0][:limite]


def listar(tipo=None, limite=300):
    with db() as c:
        sql = "SELECT * FROM recuerdos" + (" WHERE tipo=?" if tipo else "") + " ORDER BY actualizado DESC LIMIT ?"
        return [dict(f) for f in c.execute(sql, ((tipo, limite) if tipo else (limite,)))]


def corregir(id, texto):
    if es_sensible(texto) or not texto.strip():
        return "No puedo guardar ese texto."
    with db() as c:
        n = c.execute("UPDATE recuerdos SET texto=?, actualizado=? WHERE id=?", (texto.strip()[:2000], time.time(), int(id))).rowcount
    return "Recuerdo corregido." if n else "Ese recuerdo no existe."


def olvidar(id):
    with db() as c:
        n = c.execute("DELETE FROM recuerdos WHERE id=?", (int(id),)).rowcount
    return "Recuerdo eliminado." if n else "Ese recuerdo no existe."


def guardar_turno(usuario, respuesta, proveedor, canal=""):
    """canal: vacío es la charla principal; «agente:id» y «tarea:n» son las demás."""
    t = time.time()
    with db() as c:
        c.executemany("INSERT INTO mensajes(ts,rol,texto,proveedor,canal) VALUES(?,?,?,?,?)",
                      [(t, "user", censurar(usuario), proveedor, canal), (t, "assistant", censurar(respuesta), proveedor, canal)])


def guardar_mensaje(rol, texto, canal, proveedor=""):
    with db() as c:
        c.execute("INSERT INTO mensajes(ts,rol,texto,proveedor,canal) VALUES(?,?,?,?,?)", (time.time(), rol, censurar(texto)[:4000], proveedor, canal))


def historial(n=12, canal=""):
    with db() as c:
        filas = c.execute("SELECT * FROM mensajes WHERE canal=? ORDER BY id DESC LIMIT ?", (canal, n)).fetchall()
    return [dict(f) for f in reversed(filas)]


def borrar_conversacion():
    with db() as c:
        c.execute("DELETE FROM mensajes")
    return "Historial de conversación borrado."


def registrar(herramienta, detalle, estado, resultado, origen):
    with db() as c:
        c.execute("INSERT INTO acciones(ts,herramienta,detalle,estado,resultado,origen) VALUES(?,?,?,?,?,?)",
                  (time.time(), herramienta, censurar(str(detalle))[:500], estado, censurar(str(resultado))[:500], origen))


def actividad(n=60):
    with db() as c:
        return [dict(f) for f in c.execute("SELECT * FROM acciones ORDER BY id DESC LIMIT ?", (n,))]


def sumar_uso(prov, entrada, salida, usd, origen="conversación"):
    with db() as c:
        c.execute("""INSERT INTO uso VALUES(?,?,1,?,?,?) ON CONFLICT(dia,proveedor) DO UPDATE SET consultas=consultas+1,
                     entrada=entrada+excluded.entrada, salida=salida+excluded.salida, usd=usd+excluded.usd""",
                  (str(dt.date.today()), prov, entrada, salida, usd))
        c.execute("""INSERT INTO uso_origen VALUES(?,?,1,?) ON CONFLICT(dia,origen) DO UPDATE SET consultas=consultas+1, tokens=tokens+excluded.tokens""",
                  (str(dt.date.today()), origen, entrada + salida))


def uso_origen():
    with db() as c:
        return [dict(f) for f in c.execute("SELECT origen, consultas, tokens FROM uso_origen WHERE dia=? ORDER BY tokens DESC", (str(dt.date.today()),))]


def uso_hoy():
    with db() as c:
        return {f["proveedor"]: dict(f) for f in c.execute("SELECT * FROM uso WHERE dia=?", (str(dt.date.today()),))}


def exportar():
    return {"version": 1, "exportado": f"{dt.datetime.now():%Y-%m-%d %H:%M}", "recuerdos": listar(limite=100000),
            "conversacion": historial(100000)}


def salud(prov, ok, ms, motivo=""):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS salud(ts REAL, proveedor TEXT, ok INTEGER, ms INTEGER, motivo TEXT)")
        c.execute("INSERT INTO salud VALUES(?,?,?,?,?)", (time.time(), prov, int(ok), int(ms), motivo[:200]))
        c.execute("DELETE FROM salud WHERE ts<?", (time.time() - 7 * 86400,))


def salud_reciente(minutos=60):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS salud(ts REAL, proveedor TEXT, ok INTEGER, ms INTEGER, motivo TEXT)")
        return [dict(f) for f in c.execute("SELECT * FROM salud WHERE ts>? ORDER BY ts DESC LIMIT 300", (time.time() - minutos * 60,))]


def copia(conservar=7):
    """Una copia por día, comprobada, y se conservan las últimas."""
    carpeta = DATA / "copias"
    carpeta.mkdir(exist_ok=True)
    destino = carpeta / f"memoria_{dt.date.today()}.db"
    if not destino.exists():
        tmp = destino.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with db() as c:
            d = sqlite3.connect(tmp)
            c.backup(d)
            ok = d.execute("PRAGMA integrity_check").fetchone()[0]
            d.close()
        if ok != "ok":
            raise RuntimeError("La copia de la memoria no es válida.")
        tmp.replace(destino)
    for vieja in sorted(carpeta.glob("memoria_*.db"))[:-conservar]:
        vieja.unlink()
    return destino
