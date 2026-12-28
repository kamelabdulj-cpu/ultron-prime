"""Modelos intercambiables. Cada proveedor recibe y devuelve el mismo formato neutro.

charla: [{rol: user|assistant, texto}]    pasos: [{llamadas:[{id,nombre,args}], resultados:[(id,nombre,texto)], crudo}]
respuesta: {texto, llamadas, crudo, entrada, salida}
"""
import json, re, statistics, threading, time, urllib.error, urllib.parse, urllib.request
from . import local, memoria
from .base import config, set_config
from .seguridad import clave

INFO = {
    "groq": {"nombre": "Groq", "tipo": "gratuito", "modelo": "openai/gpt-oss-120b",
             "url": "https://api.groq.com/openai/v1/chat/completions", "max_chars": 15000},
    "gemini": {"nombre": "Google Gemini", "tipo": "gratuito", "modelo": "gemini-3.5-flash",
               "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "max_chars": 200000},
    "ollama": {"nombre": "Ollama (local)", "tipo": "local", "modelo": "", "url": "http://127.0.0.1:11434", "max_chars": 18000},
    "qwen": {"nombre": "IA de este PC", "tipo": "local", "modelo": "Qwen4-35B-A3B", "url": "", "max_chars": 60000, "local": "normal"},
    "qwen_libre": {"nombre": "IA de este PC, sin restricciones", "tipo": "local", "modelo": "Qwen4-35B-A3B-abliterated", "url": "", "max_chars": 60000, "local": "libre"},
    "claude": {"nombre": "Claude", "tipo": "premium", "modelo": "claude-opus-5-6",
               "url": "https://api.anthropic.com/v1/messages", "max_chars": 400000},
}
# qwen_libre no está en ningún modo: solo conversa y solo cuando el usuario lo elige
MODOS = {"gratuito": ["groq", "gemini", "qwen"], "local": ["qwen", "ollama"], "hibrido": ["qwen", "ollama", "groq", "gemini"],
         "premium": ["claude", "groq", "gemini", "qwen"]}
BASE_MODOS, FIJOS = {k: list(v) for k, v in MODOS.items()}, tuple(INFO)
# USD por millón de tokens (entrada, salida), consultado el 27/12/2026 en platform.claude.com
PRECIOS = {"claude-opus-5-6": (4, 20), "claude-sonnet-5-6": (2, 10), "claude-haiku-5-5": (.1, .5)}
PAUSA = {}   # proveedor -> (hasta, motivo)
_ollama = {"t": 0, "modelos": []}
SIN_HERRAMIENTAS = set()   # modelos que respondieron que no saben usarlas
CUOTA = {}                 # proveedor -> {restantes, limite}, según sus propias cabeceras
HILO = threading.local()   # .cuenta: consumo de la tarea que corre en este hilo


class Fallo(Exception):
    def __init__(self, motivo, espera=0, reintentar=False, capacidad=False, cedida=False):
        super().__init__(motivo)
        self.espera, self.reintentar, self.capacidad, self.cedida = espera, reintentar, capacidad, cedida


def _duracion(t):
    """«2m59.56s» o «7.66s», como las da Groq."""
    return sum(float(n) * {"h": 3600, "m": 60, "s": 1, "ms": .001}[u] for n, u in re.findall(r"([\d.]+)(ms|h|m|s)", t or ""))


def _cuota(prov, h):
    r, l = h.get("x-ratelimit-remaining-requests"), h.get("x-ratelimit-limit-requests")
    if r and r.isdigit():
        CUOTA[prov] = {"restantes": int(r), "limite": int(l) if l and l.isdigit() else 0}
        return _duracion(h.get("x-ratelimit-reset-requests")) if r == "0" else 0
    return 0


def _post(url, cuerpo, cabeceras, limite, prov=None):
    req = urllib.request.Request(url, json.dumps(cuerpo).encode(),
                                 {"content-type": "application/json", "user-agent": "ULTRON-PRIME/3.0", **cabeceras})
    try:
        with urllib.request.urlopen(req, timeout=limite) as r:
            d = json.load(r)
            if prov and (espera := _cuota(prov, r.headers)):
                d["_espera"] = espera
            return d
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e)
            err = err[0] if isinstance(err, list) else err
            err = err.get("error", err)
            detalle = err.get("message", "") if isinstance(err, dict) else str(err)
        except (ValueError, AttributeError, IndexError):
            detalle = ""
        if e.code == 429:
            try:
                espera = float(e.headers.get("retry-after") or 60)
            except ValueError:
                espera = 60
            raise Fallo("cuota agotada por ahora", max(5, min(espera, 86400)))
        if e.code in (401, 403) or (e.code == 400 and "api key" in detalle.lower()):
            raise Fallo("clave rechazada", 600)
        if e.code >= 500:
            raise Fallo(f"servicio no disponible ({e.code})", 30, True)
        raise Fallo(f"error {e.code}: {detalle[:200]}", 0, "failed_generation" in detalle or "tool call" in detalle.lower())
    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
        raise Fallo("sin conexión", 20, not isinstance(getattr(e, "reason", e), TimeoutError))


def modelos_ollama():
    if time.time() - _ollama["t"] > 20:
        try:
            with urllib.request.urlopen(INFO["ollama"]["url"] + "/api/tags", timeout=1.5) as r:
                _ollama["modelos"] = [m["name"] for m in json.load(r).get("models", []) if "embed" not in m["name"]]
        except (OSError, ValueError):
            _ollama["modelos"] = []
        _ollama["t"] = time.time()
    return _ollama["modelos"]


def modelo(prov):
    m = config()["modelos"].get(prov) or INFO[prov]["modelo"]
    if prov == "ollama":
        hay = modelos_ollama()
        return m if m in hay else (hay[0] if hay else "")
    return m


def disponible(prov):
    """(sí/no, motivo). Un estado «listo» indica configurado, no comprobado."""
    hasta, motivo = PAUSA.get(prov, (0, ""))
    if INFO[prov].get("local"):
        ok, porque = local.puede(INFO[prov]["local"])
        return (False, f"{motivo}; reintento en {int(hasta - time.time()) + 1} s") if ok and hasta > time.time() else (ok, porque)
    if prov == "ollama" and not modelo("ollama"):
        return False, "no instalado o sin modelos"
    if prov != "ollama" and not clave(prov) and not INFO[prov].get("sin_clave"):
        return False, "falta la clave"
    if hasta > time.time():
        return False, f"{motivo}; reintento en {int(hasta - time.time()) + 1} s"
    if INFO[prov]["tipo"] == "premium":
        gastado = memoria.uso_hoy().get(prov, {}).get("usd", 0)
        if gastado >= float(config()["limite_premium_usd"]):
            return False, "límite diario de gasto alcanzado"
    return True, "listo"


def modo_herramientas(prov):
    """nativas: el proveedor las admite. por texto: ULTRON se las explica y lee la respuesta. no: solo conversa."""
    if prov == "qwen_libre":
        return "no"
    return "nativas" if INFO[prov].get("herramientas", True) and modelo(prov) not in SIN_HERRAMIENTAS else "por texto"


def con_herramientas(prov):
    """Si puede ejecutar acciones o solo conversar."""
    return modo_herramientas(prov) != "no"


# ---------- herramientas para modelos que no las traen de serie ----------
LLAMADA = re.compile(r"<herramienta>\s*(\{.*?\})\s*</herramienta>", re.S)


def _guia(herramientas):
    return ("\n\nPuedes usar herramientas. Para usar una, responde SOLO con un bloque como este, sin nada más, y espera el resultado:\n"
            '<herramienta>{"nombre": "nombre_de_la_herramienta", "args": {"argumento": "valor"}}</herramienta>\n'
            "Es JSON: dentro de los textos, los saltos de línea van como \\n y las comillas como \\\". Una llamada por respuesta. Cuando ya no necesites ninguna, contesta normal, sin bloque. No inventes resultados.\nHerramientas:\n"
            + "\n".join(f"- {h['name']}: {h['description']}. Argumentos: {json.dumps(h['input_schema']['properties'], ensure_ascii=False)}. Obligatorios: {', '.join(h['input_schema']['required']) or 'ninguno'}" for h in herramientas))


def _por_texto(prov, sistema, charla, pasos, herramientas, salida=None):
    charla = list(charla)
    for p in pasos:
        charla.append({"rol": "assistant", "texto": p["crudo"]["content"]})
        charla.append({"rol": "user", "texto": "\n".join(f"<resultado herramienta=\"{n}\">\n{t}\n</resultado>" for _, n, t in p["resultados"])})
    r = ADAPTADOR[prov](prov, sistema + _guia(herramientas), charla, (), (), salida)
    llamadas = []
    if "<herramienta>" in r["texto"]:
        try:
            m = LLAMADA.search(r["texto"])
            d = json.loads(m[1], strict=False)
            llamadas = [{"id": "t0", "nombre": str(d["nombre"]), "args": d.get("args") or {}}]
        except (TypeError, ValueError, KeyError):  # se le dice que lo escribió mal; no se adivina
            llamadas = [{"id": "t0", "nombre": "formato_incorrecto", "args": {}}]
    return {**r, "llamadas": llamadas, "crudo": {"role": "assistant", "content": r["texto"]}}


def medidas():
    """Fallos y tiempo de respuesta de la última hora."""
    por = {}
    for f in memoria.salud_reciente():
        por.setdefault(f["proveedor"], []).append(f)
    return {p: {"consultas": len(fs), "fallos": sum(not f["ok"] for f in fs), "ms": int(statistics.median([f["ms"] for f in fs if f["ok"]] or [0]))} for p, fs in por.items()}


def _peso(p, m):
    """Cuánto conviene evitarlo ahora. En tramos anchos, para no saltar de uno a otro por poca cosa."""
    x = m.get(p, {"consultas": 0, "fallos": 0, "ms": 0})
    c = CUOTA.get(p, {})
    return (2 if x["consultas"] >= 4 and x["fallos"] / x["consultas"] >= .5 else 0) + (1 if c.get("limite") and c["restantes"] / c["limite"] < .05 else 0) \
        + (1 if x["ms"] > 45000 else 0)


def candidatos(tamano, herramientas=False, privado=False, sin_pago=False):
    """A quién preguntar, en orden. El modo que eligió el usuario manda en privacidad y coste; dentro de cada tipo decide cómo van respondiendo."""
    orden = MODOS.get(config()["modo"], MODOS["gratuito"])
    if privado:  # nada sale del PC, sea cual sea el modo
        orden = [p for p in INFO if INFO[p]["tipo"] == "local" and p != "qwen_libre"]
    sirven = [p for p in orden if tamano <= INFO[p]["max_chars"] and not (sin_pago and INFO[p]["tipo"] == "premium") and disponible(p)[0] and not (herramientas and not con_herramientas(p))]
    if len(sirven) < 2:
        return sirven
    m, tipos = medidas(), []
    for p in sirven:
        if INFO[p]["tipo"] not in tipos:
            tipos.append(INFO[p]["tipo"])
    return sorted(sirven, key=lambda p: (tipos.index(INFO[p]["tipo"]), _peso(p, m) + (1 if herramientas and modo_herramientas(p) == "por texto" else 0)))


# ---------- proveedores añadidos por el usuario (cualquier servicio compatible con OpenAI) ----------
def cargar_propios():
    for p in [p for p in INFO if p not in FIJOS]:
        del INFO[p], ADAPTADOR[p]
    for k, v in BASE_MODOS.items():
        MODOS[k][:] = v
    for x in config().get("proveedores_propios") or []:
        INFO[x["id"]] = {"nombre": x["nombre"], "tipo": x["tipo"], "modelo": x["modelo"], "url": x["url"], "max_chars": x["max_chars"], "herramientas": x["herramientas"], "propio": True, "sin_clave": x["tipo"] == "local"}
        ADAPTADOR[x["id"]] = _openai
        for modo in {"local": ("local", "hibrido"), "gratuito": ("gratuito", "hibrido", "premium"), "premium": ("premium",)}[x["tipo"]]:
            MODOS[modo].append(x["id"])


def guardar_propio(d):
    nombre, url, mod, tipo = (str(d.get(k, "")).strip() for k in ("nombre", "url", "modelo", "tipo"))
    u = urllib.parse.urlparse(url)
    local_ = u.hostname in ("127.0.0.1", "localhost", "::1")
    if not nombre or not mod or tipo not in ("local", "gratuito", "premium"):
        raise ValueError("Falta el nombre, el modelo o el tipo.")
    if u.username or not (u.scheme == "https" and u.hostname or u.scheme == "http" and local_):
        raise ValueError("La dirección debe empezar por https, o ser de este PC.")
    if tipo == "local" and not local_:
        raise ValueError("Solo es local si la dirección es de este PC.")
    if not u.path.rstrip("/").endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"
    id = "x_" + (re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_") or "ia")[:24]
    lista = [x for x in config().get("proveedores_propios") or [] if x["id"] != id]
    set_config(proveedores_propios=[*lista, {"id": id, "nombre": nombre[:40], "url": url, "modelo": mod[:100], "tipo": tipo, "herramientas": bool(d.get("herramientas", True)),
                                             "max_chars": max(4000, min(400000, int(d.get("max_chars") or 24000)))}])
    if d.get("clave"):
        from .seguridad import guardar_clave
        guardar_clave(id, str(d["clave"]))
    PAUSA.pop(id, None)
    cargar_propios()
    return id


def borrar_propio(id):
    if id in FIJOS or id not in INFO:
        raise ValueError("Ese proveedor no se puede quitar.")
    from .seguridad import guardar_clave
    set_config(proveedores_propios=[x for x in config().get("proveedores_propios") or [] if x["id"] != id])
    guardar_clave(id, "")
    cargar_propios()


def _openai(prov, sistema, charla, pasos, herramientas, salida=None):
    con_imagen = any(m.get("imagen") for m in charla)
    msgs = [{"role": "system", "content": sistema}] + [{"role": m["rol"], "content": [{"type": "text", "text": m["texto"]}, {"type": "image_url", "image_url": {"url": m["imagen"]}}]
                                                       if m.get("imagen") else m["texto"]} for m in charla]
    for p in pasos:
        msgs.append(p["crudo"])
        msgs += [{"role": "tool", "tool_call_id": i, "name": n, "content": t} for i, n, t in p["resultados"]]
    cuerpo = {"model": modelo(prov), "messages": msgs, "max_tokens": salida or (1500 if prov == "groq" else 4000)}
    if herramientas:
        cuerpo["tools"] = [{"type": "function", "function": {"name": h["name"], "description": h["description"],
                            "parameters": h["input_schema"]}} for h in herramientas]
    if INFO[prov].get("local"):
        cuerpo["chat_template_kwargs"] = {"enable_thinking": False}  # pensando tarda minutos en contestar
        cuerpo["max_tokens"] = salida or 1500
        if herramientas or con_imagen:
            cuerpo["temperature"] = .3  # con la de charla (1.0) a veces escribe mal un nombre de archivo, y luego se copia a sí misma
        try:
            d = local.pedir(INFO[prov]["local"], cuerpo, *((280, "usuario") if getattr(HILO, "cuenta", None) is None else (420, "agente")), vision=con_imagen)
        except local.Cedida as e:
            raise Fallo(str(e), cedida=True)
        except local.NoPuede as e:
            raise Fallo(str(e), 15)
    else:
        try:
            d = _post(INFO[prov]["url"], cuerpo, {"authorization": "Bearer " + clave(prov)} if clave(prov) else {}, 240 if INFO[prov]["tipo"] == "local" else 90, prov)
        except Fallo as f:
            if herramientas and re.search(r"(?:not|n't) support (?:tools|tool use|function)|tools? (?:is|are) not supported", str(f), re.I):
                SIN_HERRAMIENTAS.add(modelo(prov))
                raise Fallo("ese modelo no sabe usar herramientas", capacidad=True)
            raise
        if d.get("_espera"):
            PAUSA[prov] = (time.time() + d["_espera"], "cuota agotada por ahora")
    try:
        m = d["choices"][0]["message"]
    except (KeyError, IndexError):
        raise Fallo("respuesta vacía", 0, True)
    # extra_content lleva las firmas que Gemini exige recibir de vuelta
    crudo = {"role": "assistant", "content": m.get("content") or ""}
    if m.get("tool_calls"):
        crudo["tool_calls"] = m["tool_calls"]
    if m.get("extra_content"):
        crudo["extra_content"] = m["extra_content"]
    llamadas = []
    for c in m.get("tool_calls") or []:
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except ValueError:
            args = None
        llamadas.append({"id": c["id"], "nombre": c["function"]["name"], "args": args})
    u = d.get("usage") or {}
    return {"texto": m.get("content") or "", "llamadas": llamadas, "crudo": crudo, "modelo": d.get("model"),
            "entrada": u.get("prompt_tokens", 0), "salida": u.get("completion_tokens", 0)}


def _ollama_chat(prov, sistema, charla, pasos, herramientas, salida=None):
    msgs = [{"role": "system", "content": sistema}] + [{"role": m["rol"], "content": m["texto"]} for m in charla]
    for p in pasos:
        msgs.append(p["crudo"])
        msgs += [{"role": "tool", "tool_name": n, "content": t} for _, n, t in p["resultados"]]
    cuerpo = {"model": modelo(prov), "messages": msgs, "stream": False, "options": {"num_ctx": 8192}}
    if herramientas:
        cuerpo["tools"] = [{"type": "function", "function": {"name": h["name"], "description": h["description"],
                            "parameters": h["input_schema"]}} for h in herramientas]
    try:
        d = _post(INFO[prov]["url"] + "/api/chat", cuerpo, {}, 240)
    except Fallo as f:
        if "does not support tools" not in str(f):
            raise
        SIN_HERRAMIENTAS.add(modelo(prov))  # antes seguía sin ellas y el modelo podía decir que había actuado
        raise Fallo("ese modelo no sabe usar herramientas", capacidad=True)
    m = d["message"]
    crudo = {k: m[k] for k in ("role", "content", "tool_calls") if k in m}
    llamadas = [{"id": str(i), "nombre": c["function"]["name"], "args": c["function"].get("arguments") or {}}
                for i, c in enumerate(m.get("tool_calls") or [])]
    return {"texto": m.get("content", ""), "llamadas": llamadas, "crudo": crudo, "modelo": d.get("model"),
            "entrada": d.get("prompt_eval_count", 0), "salida": d.get("eval_count", 0)}


def _claude(prov, sistema, charla, pasos, herramientas, salida=None):
    msgs = [{"role": m["rol"], "content": m["texto"]} for m in charla]
    for p in pasos:
        msgs.append({"role": "assistant", "content": p["crudo"]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": t}
                                                 for i, _, t in p["resultados"]]})
    cuerpo = {"model": modelo(prov), "max_tokens": salida or 4000, "system": sistema, "messages": msgs}
    if herramientas:
        cuerpo["tools"] = herramientas
    d = _post(INFO[prov]["url"], cuerpo, {"x-api-key": clave(prov), "anthropic-version": "2023-06-01"}, 90)
    return {"texto": " ".join(b["text"] for b in d["content"] if b["type"] == "text"), "crudo": d["content"], "modelo": d.get("model"),
            "llamadas": [{"id": b["id"], "nombre": b["name"], "args": b["input"]} for b in d["content"] if b["type"] == "tool_use"],
            "entrada": d["usage"]["input_tokens"], "salida": d["usage"]["output_tokens"]}


ADAPTADOR = {"groq": _openai, "gemini": _openai, "ollama": _ollama_chat, "claude": _claude, "qwen": _openai, "qwen_libre": _openai}


def pedir(prov, sistema, charla, pasos=(), herramientas=(), origen="conversación", salida=None):
    """Una consulta, con un solo reintento si el fallo es pasajero. Anota cómo respondió, para elegir mejor la próxima vez."""
    from . import autoconocimiento
    ini, pedido = time.time(), autoconocimiento.nombre_modelo(prov)
    for intento in (0, 1):
        try:
            # los pasos ya hechos deben volver en el mismo formato en que se pidieron
            r = (_por_texto if herramientas and modo_herramientas(prov) == "por texto" else ADAPTADOR[prov])(*(prov, sistema, charla, pasos, herramientas, salida))
            break
        except Fallo as f:
            if f.capacidad and intento == 0 and not pasos:
                continue  # acaba de decir que no las admite: ahora por texto
            if f.reintentar and intento == 0:
                time.sleep(.8)
                continue
            if f.espera:
                PAUSA[prov] = (time.time() + f.espera, str(f))
            if not f.capacidad and not f.cedida:
                memoria.salud(prov, False, (time.time() - ini) * 1000, str(f))
            raise
    if PAUSA.get(prov, (0,))[0] <= time.time() or CUOTA.get(prov, {}).get("restantes") != 0:
        PAUSA.pop(prov, None)
    memoria.salud(prov, True, (time.time() - ini) * 1000)
    usd = 0
    if INFO[prov]["tipo"] == "premium":
        pe, ps = PRECIOS.get(modelo(prov), (4, 20))
        usd = (r["entrada"] * pe + r["salida"] * ps) / 1e6
    memoria.sumar_uso(prov, r["entrada"], r["salida"], usd, origen)
    if (c := getattr(HILO, "cuenta", None)) is not None:
        c["consultas"] += 1
        c["tokens"] += r["entrada"] + r["salida"]
        c["usd"] += usd
    autoconocimiento.anotar(prov, pedido, r, (time.time() - ini) * 1000)
    return r


def estado():
    uso, activos, m = memoria.uso_hoy(), MODOS.get(config()["modo"], []), medidas()
    out = []
    for p, i in INFO.items():
        ok, motivo = disponible(p)
        u = uso.get(p, {})
        out.append({"id": p, "nombre": i["nombre"], "tipo": i["tipo"], "modelo": modelo(p), "ok": ok, "motivo": motivo,
                    "en_uso": p in activos, "herramientas": con_herramientas(p), "modo_herramientas": modo_herramientas(p), "propio": bool(i.get("propio")), "medidas": m.get(p), "cuota": CUOTA.get(p), "url": i["url"] if i.get("propio") else "", "consultas": u.get("consultas", 0),
                    "tokens": u.get("entrada", 0) + u.get("salida", 0), "usd": round(u.get("usd", 0), 4)})
    return out
