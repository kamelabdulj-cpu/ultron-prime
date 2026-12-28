"""Controlar ULTRON desde el celular, en la misma red Wi-Fi.
Cada celular se empareja con un código de un solo uso y recibe su propia llave; de ella solo se guarda la huella. La conexión no va cifrada,
así que lo delicado (claves, permisos, Developer Mode, mejoras, emparejar) solo se puede hacer desde el PC."""
import hashlib, hmac, ipaddress, re, secrets, time
from . import memoria
from .base import LOCK, config, set_config

DURA, INTENTOS, MAXIMO = 300, 5, 8
CODIGO = {"valor": "", "hasta": 0.0, "fallos": 0}
RED = {"ips": [], "error": "", "ts": 0.0}
VISTOS = {}
LEER = {"/api/state", "/api/historial", "/api/avisos", "/api/memoria", "/api/actividad", "/api/eventos", "/api/uso", "/api/catalogo_league", "/api/agentes", "/api/permitidas",
        "/api/centro", "/api/version", "/api/conversacion", "/api/informe", "/api/actividad_viva", "/api/tarea", "/api/estudio", "/api/estudio_imagen", "/api/widget", "/api/pulso"}
HACER = {"/api/command", "/api/confirm", "/api/detener", "/api/parada", "/api/memoria", "/api/league", "/api/perfil", "/api/aviso_leido", "/api/tarea", "/api/tarea_cancelar", "/api/objetivo", "/api/conversar", "/api/estudio"}


def _cfg():
    return {"activo": False, "dispositivos": [], **(config().get("movil") or {})}


def activo():
    return bool(_cfg()["activo"])


def _huella(llave):
    return hashlib.sha256(llave.encode()).hexdigest()


def anti(llave):
    """La segunda llave, la que lleva la página: la cookie sola no basta para dar órdenes."""
    return hmac.new(llave.encode(), b"pagina", hashlib.sha256).hexdigest()[:40]


def host_valido(host, puerto):
    """Solo direcciones de una red doméstica: evita que una web se haga pasar por esta con un dominio propio."""
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d+)", host or "")
    try:
        ip = ipaddress.ip_address(m[1]) if m and int(m[2]) == puerto else None
    except ValueError:
        return False
    return bool(ip and (ip.is_loopback or any(ip in ipaddress.ip_network(r) for r in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"))))


def llave_de(cookie):
    m = re.search(r"(?:^|;\s*)ultron=([\w-]{20,80})(?:;|$)", cookie or "")
    return m[1] if m else ""


def dispositivo(cookie, rol=""):
    """El celular emparejado con esa cookie. La llave de un widget solo vale para el widget: con ella no se entra ni se dan órdenes."""
    llave = str(cookie or "") if rol else llave_de(cookie)
    if not re.fullmatch(r"[\w-]{20,80}", llave) or not activo():
        return None
    h = _huella(llave)
    d = next((d for d in _cfg()["dispositivos"] if hmac.compare_digest(d["huella"], h) and d.get("rol", "") == rol), None)
    if d:
        VISTOS[d["id"]] = time.time()
    return d


def nuevo_codigo():
    if not activo():
        raise ValueError("Primero activa el acceso desde el celular.")
    CODIGO.update(valor=f"{secrets.randbelow(10**8):08d}", hasta=time.time() + DURA, fallos=0)


def emparejar(codigo, nombre, rol=""):
    """Devuelve la llave del celular. Tras unos fallos el código deja de servir, para que nadie lo adivine probando."""
    with LOCK:
        if not activo() or not CODIGO["valor"] or time.time() > CODIGO["hasta"]:
            raise ValueError("El código caducó. Genera otro en el PC, en Dispositivos.")
        if not hmac.compare_digest(re.sub(r"\D", "", str(codigo)).encode(), CODIGO["valor"].encode()):
            CODIGO["fallos"] += 1
            if CODIGO["fallos"] >= INTENTOS:
                CODIGO["valor"] = ""
            raise ValueError("Ese código no es correcto.")
        c = _cfg()
        if len(c["dispositivos"]) >= MAXIMO:
            raise ValueError("Ya hay demasiados celulares conectados. Quita alguno en el PC.")
        CODIGO["valor"] = ""
        llave, d = secrets.token_urlsafe(32), {"id": secrets.token_hex(4), "nombre": re.sub(r"[^\w .'-]", "", str(nombre))[:30].strip() or "Celular", "creado": time.time(), **({"rol": rol} if rol else {})}
        set_config(movil={**c, "dispositivos": [*c["dispositivos"], {**d, "huella": _huella(llave)}]})
    memoria.registrar("celular", d["nombre"], "conectado", "Se emparejó con un código.", "red de casa")
    return llave


def ajustar(d):
    """Solo desde el PC."""
    c = _cfg()
    if "activo" in d:
        set_config(movil={**c, "activo": bool(d["activo"])})
        CODIGO["valor"] = ""
        memoria.registrar("celular", "acceso por la red", "activado" if d["activo"] else "desactivado", "", "panel de Dispositivos")
    if d.get("quitar"):
        set_config(movil={**c, "dispositivos": [x for x in c["dispositivos"] if x["id"] != d["quitar"]]})
        memoria.registrar("celular", d["quitar"], "quitado", "", "panel de Dispositivos")
    if d.get("codigo"):
        nuevo_codigo()
    return vista()


def red(d):
    RED.update(ips=[str(x) for x in d.get("ips") or []][:4], error=str(d.get("error") or "")[:200], ts=time.time())


def _qr(texto):
    import qrcode
    q = qrcode.QRCode(border=2)
    q.add_data(texto)
    m = q.get_matrix()
    n = len(m)
    p = "".join(f"M{x} {y}h1v1h-1z" for y, f in enumerate(m) for x, v in enumerate(f) if v)
    return f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {n} {n}' shape-rendering='crispEdges'><path fill='#fff' d='M0 0h{n}v{n}H0z'/><path d='{p}'/></svg>"


PUERTO = 8720


def vista():
    c, viva = _cfg(), time.time() - RED["ts"] < 12
    url = f"http://{RED['ips'][0]}:{PUERTO}/" if viva and RED["ips"] and c["activo"] else ""
    v = {"activo": c["activo"], "url": url, "error": RED["error"], "aplicacion": viva,
         "dispositivos": [{**{k: d[k] for k in ("id", "nombre", "creado")}, "visto": VISTOS.get(d["id"], 0), "widget": d.get("rol") == "widget"} for d in c["dispositivos"]]}
    if CODIGO["valor"] and time.time() < CODIGO["hasta"]:
        v.update(codigo=CODIGO["valor"], quedan=int(CODIGO["hasta"] - time.time()), qr=_qr(f"{url}#{CODIGO['valor']}") if url else "")
    return v
