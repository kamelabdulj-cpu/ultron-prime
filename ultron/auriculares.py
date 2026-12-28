"""Headset Battery Engine: qué auriculares hay conectados y su batería REAL, cuando el aparato la da.

Solo lee lo que Windows ya sabe (Configuration Manager). No abre el canal de audio ni el HID, y no envía nada al aparato, así que no puede
interferir con el sonido ni con un juego. Si un aparato no informa su batería, se dice; nunca se estima.
Para añadir otros auriculares: una entrada en RECEPTORES y, si tienen un protocolo documentado, una función en su clave «leer» que devuelva (porcentaje, carga)."""
import ctypes, re, struct, time, uuid
from . import avisos, bus
from .base import LOCK, WIN, config, load, plain, save

SIN_BATERIA = ("El receptor USB (chip Jieli 4C4A:4155) no transmite la batería: solo envía 16 botones multimedia y no hay ninguna consulta documentada. "
               "Conectados al PC por Bluetooth, Windows sí puede dar el porcentaje real.")
# Ese VID/PID es el de fábrica del chip y lo comparten muchas marcas: por eso también se exige el nombre.
RECEPTORES = [{"id": "fiddler-hpgat01", "nombre": "FIDDLER Z FD-HPGAT01", "usb": "USB\\VID_4C4A&PID_4155", "marca": r"HPGAT01", "leer": None, "motivo": SIN_BATERIA}]
UMBRALES = [20, 10, 5]
HISTERESIS = 5            # puntos que debe subir para volver a avisar del mismo umbral
FRESCA = 3 * 3600         # con una lectura más vieja no se avisa
ESTADO = {"lista": [], "ts": 0.0, "sigue": 0.0, "ms": 0.0, "error": ""}

_BT, _DISP = "{83DA6326-97A6-4088-9453-A1923F573B29}", "{104EA319-6EE2-4701-BD47-8DDBF425BBE5}"
CONECTADO, BATERIA, LEIDA = (_BT, 15), (_DISP, 2), (_DISP, 7)
NOMBRE, NOMBRE_USB = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14), ("{540B947E-8B40-45BC-A8A2-6A0B894CBDA2}", 4)
MANOS_LIBRES = "{0000111E-0000-1000-8000-00805F9B34FB}"   # el perfil Bluetooth por el que los auriculares informan su batería


# ---------- lectura de Windows ----------
def _ids(enumerador):
    """Aparatos presentes de un enumerador («BTHENUM») o modelo («USB\\VID_…&PID_…»)."""
    cm, n = ctypes.WinDLL("cfgmgr32"), ctypes.c_ulong()
    if cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(n), enumerador, 0x101) or n.value < 2:
        return []
    b = ctypes.create_unicode_buffer(n.value)
    return [x for x in b[:n.value].split("\0") if x] if not cm.CM_Get_Device_ID_ListW(enumerador, b, n, 0x101) else []


def _dato(aparato, clave):
    cm, nodo, tipo, n = ctypes.WinDLL("cfgmgr32"), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong(512)
    if cm.CM_Locate_DevNodeW(ctypes.byref(nodo), aparato, 0):
        return None
    b, k = ctypes.create_string_buffer(512), uuid.UUID(clave[0]).bytes_le + struct.pack("<I", clave[1])
    if cm.CM_Get_DevNode_PropertyW(nodo, k, ctypes.byref(tipo), b, ctypes.byref(n), 0):
        return None
    r = b.raw[:n.value]
    if tipo.value == 0x12:
        return r.decode("utf-16-le", "replace").rstrip("\0")
    if tipo.value == 0x11:
        return r[:1] != b"\0"
    if tipo.value == 0x10:  # FILETIME
        return struct.unpack("<Q", r)[0] / 1e7 - 11644473600
    return int.from_bytes(r, "little") if tipo.value in (3, 5, 7, 9) else None


def _leer():
    """Una foto de ahora mismo. Tarda milisegundos."""
    out, ahora = [], time.time()
    for p in RECEPTORES:
        for i in _ids(p["usb"]):
            if "&MI_" in i.upper() or not re.search(p["marca"], _dato(i, NOMBRE_USB) or "", re.I):
                continue
            pct, carga = p["leer"](i) if p["leer"] else (None, None)
            out.append({"id": p["id"], "nombre": p["nombre"], "conexion": "receptor USB de 2.4 GHz", "bateria": pct, "carga": carga, "leida": ahora if pct is not None else None,
                        "metodo": "consulta al receptor" if p["leer"] else "ninguno disponible", "motivo": "" if pct is not None else p["motivo"]})
            break
    for i in _ids("BTHENUM"):
        if not i.upper().startswith("BTHENUM\\" + MANOS_LIBRES) or not _dato(i, CONECTADO):
            continue
        nombre = re.sub(r"\s*Hands-?Free AG$", "", _dato(i, NOMBRE) or "Auriculares Bluetooth")
        p, pct = next((p for p in RECEPTORES if re.search(p["marca"] + "|fiddler", nombre, re.I)), None), _dato(i, BATERIA)
        pct = pct if isinstance(pct, int) and 0 <= pct <= 100 else None
        out.append({"id": "bt-" + i.rsplit("&", 1)[-1].split("_")[0].lower(), "nombre": p["nombre"] if p else nombre, "conexion": "Bluetooth", "bateria": pct, "carga": None, "leida": _dato(i, LEIDA) if pct is not None else None,
                    "metodo": "Windows, perfil manos libres (saltos de 10 %)" if pct is not None else "ninguno disponible", "motivo": "" if pct is not None else "Estos auriculares todavía no han informado su batería a Windows."})
    return out


# ---------- seguimiento ----------
def ajustes():
    return {"avisos": True, "umbrales": UMBRALES, **(config().get("auriculares") or {})}


def validar(d):
    """Ajustes que llegan de la interfaz."""
    u = d.get("umbrales", ajustes()["umbrales"])
    if not isinstance(u, list) or not 1 <= len(u) <= 5 or not all(type(x) is int and 1 <= x <= 95 for x in u):
        raise ValueError("Los niveles de aviso deben ser números del 1 al 95.")
    return {"avisos": bool(d.get("avisos", ajustes()["avisos"])), "umbrales": sorted(set(u), reverse=True)}


def _avisar(a):
    """Un aviso por umbral. No se repite hasta que la batería sube y vuelve a bajar, ni tras reiniciar ULTRON."""
    if a["bateria"] is None or not a["leida"] or time.time() - a["leida"] > FRESCA:
        return
    c, dados = ajustes(), load("auriculares.json", {})
    ultimo, pct = dados.get(a["id"], 101), a["bateria"]
    if ultimo <= 100 and pct >= ultimo + HISTERESIS:
        ultimo = min((u for u in c["umbrales"] if pct < u + HISTERESIS and u > ultimo), default=101)
    cruza = min((u for u in c["umbrales"] if pct <= u), default=None)
    if cruza is not None and cruza < ultimo:
        ultimo = cruza
        if c["avisos"]:
            grave = c["umbrales"].index(cruza)
            avisos.avisar(["Batería baja", "Batería crítica", "Batería extremadamente baja"][min(grave, 2)], f"{a['nombre']}: queda {pct} %.", "alta" if grave == 0 else "urgente", "auriculares", "bateria-" + a["id"])
    if ultimo != dados.get(a["id"], 101):
        save("auriculares.json", {**dados, a["id"]: ultimo})


def revisar(forzar=False, jugando=False):
    """La llama el ciclo de contexto, que ya existía: no hay hilo ni proceso propios. En partida mira cada 2 minutos."""
    if not WIN or not forzar and time.time() < ESTADO["sigue"]:
        return
    with LOCK:
        t = time.perf_counter()
        antes = {a["id"]: a for a in ESTADO["lista"]}
        try:
            lista, ESTADO["error"] = _leer(), ""
        except (OSError, ValueError, struct.error) as e:
            ESTADO["error"], lista = str(e), []
        ESTADO.update(lista=lista, ts=time.time(), ms=round((time.perf_counter() - t) * 1000, 2), sigue=time.time() + (120 if jugando else 20 if lista else 40))
    ahora = {a["id"]: a for a in lista}
    if antes.keys() != ahora.keys():
        for i in ahora.keys() - antes.keys():
            bus.publicar("nucleo", "auriculares_conectados", {"nombre": ahora[i]["nombre"], "conexion": ahora[i]["conexion"]}, "baja")
        for i in antes.keys() - ahora.keys():
            bus.publicar("nucleo", "auriculares_desconectados", {"nombre": antes[i]["nombre"], "conexion": antes[i]["conexion"]}, "baja")
    for a in lista:
        _avisar(a)


def vista():
    """Primero los que sí dan batería."""
    return {"lista": sorted(ESTADO["lista"], key=lambda a: a["bateria"] is None), "ts": ESTADO["ts"], "error": ESTADO["error"], "ajustes": ajustes()}


def texto():
    revisar(forzar=True)
    l = vista()["lista"]
    if not l:
        return "No veo auriculares inalámbricos conectados a este PC." if WIN and not ESTADO["error"] else "No pude consultar los auriculares."
    out = []
    for a in l:
        if a["bateria"] is None:
            out.append(f"{a['nombre']}, por {a['conexion']}: no puedo saber la batería. {a['motivo']}")
        else:
            m = int((time.time() - (a["leida"] or time.time())) / 60)
            out.append(f"{a['nombre']}, por {a['conexion']}: {a['bateria']} % de batería, según Windows{f' hace {m} min' if 0 < m < 120 else f' hace {m // 60} horas' if m >= 120 else ''}.")
    return " ".join(out)


def es_pregunta(q):
    return bool(re.fullmatch(r"(?:(?:cuanta|que|dime la|como (?:esta|va) la|nivel de|ver la) )?bateria (?:(?:tienen|les queda a|queda en|hay en|de|en) )?(?:mis |los |las |el |la )?(?:auriculares|audifonos|cascos|headset|fiddler)(?: z)?", plain(q)))
