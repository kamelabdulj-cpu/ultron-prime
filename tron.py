"""Núcleo de ULTRON PRIME: servicio local. La interfaz es un programa aparte y puede cerrarse sin detenerlo."""
import base64, hashlib, json, os, re, secrets, subprocess, sys, threading, time, webbrowser
from urllib.parse import parse_qsl, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def red_de_seguridad():
    """Antes de cargar nada: si una mejora instalada impide arrancar dos veces seguidas, repone el archivo anterior."""
    datos = Path(os.environ.get("TRON_DATOS") or Path(__file__).resolve().parent / "datos")
    marca = datos / "mejora_activa.json"
    try:
        m = json.loads(marca.read_text(encoding="utf-8"))
        if not m.get("id"):
            return
        if m["arranques"] >= 2:
            destino = Path(__file__).resolve().parent / m["archivo"]
            if hashlib.sha256(destino.read_bytes()).hexdigest() == m["huella"]:
                destino.write_bytes(Path(m["respaldo"]).read_bytes())
            (datos / "mejora_revertida.json").write_text(json.dumps({"id": m["id"]}), encoding="utf-8")
            marca.write_text("{}", encoding="utf-8")
        else:
            marca.write_text(json.dumps({**m, "arranques": m["arranques"] + 1}), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        pass  # sin marca no hay nada que reponer


if __name__ == "__main__":
    red_de_seguridad()

from ultron import aislado, VERSION, agentes, auriculares, autoconocimiento, automatizaciones, avisos, bus, cerebro, contexto, dev, diagnostico, estudio, hud, local, memoria, mejora, modelos, modulos, movil, musica, noche, objetivos, proveedores, seguridad, tresd, voz
from ultron.base import BASE, DATA, WIN, carpeta_trabajo as base_trabajo, config, load, save, set_config
from ultron.herramientas import cpu_loop, due_reminders, stats

PORT = int(os.environ.get("TRON_PORT", "8717"))
TOKEN = secrets.token_urlsafe(24)
UI = BASE / "interfaz"
movil.PUERTO = PORT + 3
TIPOS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' blob: data:; "
       "connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def recordatorios():
    while True:
        for t in due_reminders():
            avisos.avisar("Recordatorio", t, "urgente", "recordatorios")
        time.sleep(3)


def estado():
    c = config()
    provs = proveedores.estado()
    activo = next((p for m in proveedores.MODOS.get(c["modo"], []) for p in provs if p["id"] == m and p["ok"]), None)
    t = agentes.listar(8)
    return {"version": VERSION, "stats": stats(), "city": c["city"], "modo": c["modo"], "parada": c["parada"], "brain": bool(activo),
            "modelo": f"{activo['nombre']}, {activo['modelo']}" if activo else "", "limite": c["limite_premium_usd"], "modelos_fijos": c["modelos"],
            "proveedores": provs, "ia_local": local.estado(), "recuerdos": len(memoria.listar()), "reminders": len(load("recordatorios.json", [])), "notes": len(load("notas.json", [])),
            "perfil": c["perfil"], "perfiles": {k: v["nombre"] for k, v in avisos.PERFILES.items()}, "animar": avisos.perfil()["animar"],
            "jugando": contexto.ESTADO["jugando"], "ventana": contexto.ESTADO["ventana"], "voz": voz.estado(),
            "modulos": [m.vista() for m in modulos.MODULOS.values()], "avisos": avisos.listar(20), "ocupado": cerebro.TURNO.locked(), "fondo": cerebro.pulso()["tareas"],
            "tareas": [{k: x[k] for k in ("id", "agente", "encargo", "estado")} for x in t if x["estado"] in ("en curso", "en espera")],
            "automatizaciones_pausadas": bool(c.get("automatizaciones_pausadas")), "auto_gaming": c["auto_gaming"], "avisos_voz": c["avisos_voz"],
            "silencio": c["silencio"], "reglas_avisos": c["reglas_avisos"], "confirmar_lol": c.get("confirmar_lol", True), "turbo": c["turbo"], "musica": musica.vista(), "auriculares": auriculares.vista(), "movil": {"activo": movil.activo(), "puerto": movil.PUERTO}, "tv": bool(c["tv"].get("serie"))}


def configurar(d):
    cambios = {}
    if d.get("city"):
        cambios["city"] = str(d["city"]).strip()[:80]
    if d.get("modo") in proveedores.MODOS:
        cambios["modo"] = d["modo"]
    if "limite" in d:
        cambios["limite_premium_usd"] = max(0.0, min(float(d["limite"]), 1000.0))
    if isinstance(d.get("modelos"), dict):
        cambios["modelos"] = {k: str(v).strip()[:100] for k, v in d["modelos"].items() if k in proveedores.INFO}
    for k in ("auto_gaming", "avisos_voz", "confirmar_lol", "turbo"):
        if isinstance(d.get(k), bool):
            cambios[k] = d[k]
    if isinstance(d.get("silencio"), dict):
        s = d["silencio"]
        for k in ("desde", "hasta"):
            time.strptime(s[k], "%H:%M")
        cambios["silencio"] = {"activo": bool(s.get("activo")), "desde": s["desde"], "hasta": s["hasta"]}
    if isinstance(d.get("reglas_avisos"), dict):
        cambios["reglas_avisos"] = {str(k)[:30]: v for k, v in d["reglas_avisos"].items() if v in ("silenciar", "siempre")}
    if isinstance(d.get("voz"), dict):
        cambios["voz"] = {**config()["voz"], **{k: v for k, v in d["voz"].items() if k in ("palabra", "interrumpir", "siempre", "muda") and isinstance(v, bool)
                                               or k == "modelo" and v in voz.MODELOS or k == "nombre" and isinstance(v, str)}}
    if isinstance(d.get("auriculares"), dict):
        cambios["auriculares"] = auriculares.validar(d["auriculares"])
    set_config(**cambios)
    for prov, valor in (d.get("claves") or {}).items():
        if valor:
            seguridad.guardar_clave(prov, "" if valor == "borrar" else str(valor))
            proveedores.PAUSA.pop(prov, None)
    return {"ok": True}


def probar(d):
    p = d["id"]
    proveedores.PAUSA.pop(p, None)
    ok, motivo = proveedores.disponible(p)
    if not ok:
        return {"ok": False, "text": motivo}
    try:
        r = proveedores.pedir(p, "Responde en español.", [{"rol": "user", "texto": "Di solo: listo"}], origen="prueba")
        return {"ok": True, "text": "Funciona. Respondió: " + r["texto"].strip()[:80]}
    except proveedores.Fallo as f:
        return {"ok": False, "text": str(f)}


def editar_memoria(d):
    return {"text": {"nuevo": lambda: memoria.recordar(d["texto"], d.get("tipo", "hecho")), "corregir": lambda: memoria.corregir(d["id"], d["texto"]),
                     "olvidar": lambda: memoria.olvidar(d["id"]), "borrar_conversacion": memoria.borrar_conversacion}[d["accion"]]()}


def gestionar_modulo(d):
    if d["id"] not in modulos.MODULOS:
        raise ValueError("Ese módulo no existe.")
    {"activar": lambda: modulos.activar(d["id"]), "detener": lambda: modulos.activar(d["id"], False), "reiniciar": lambda: modulos.reiniciar(d["id"]),
     "permiso": lambda: modulos.permiso(d["id"], d["permiso"], d["si"])}[d["accion"]]()
    return {"ok": True}


def league(d):
    """Botones del panel de League: solo rutas conocidas, y el puente vuelve a validar contra el estado real."""
    m = modulos.MODULOS["league"]
    if d["ruta"] not in ("aceptar", "marcar", "confirmar", "banca", "sala", "salir", "roles", "buscar", "invitacion") or not m.permiso("controlar") or config()["parada"]:
        raise ValueError("Acción no permitida.")
    try:
        m.pedir(d["ruta"], d.get("datos") or {})
        ok, t = True, "Hecho."
    except RuntimeError as e:
        ok, t = False, str(e)
    memoria.registrar("league:" + d["ruta"], d.get("datos"), "hecha" if ok else "falló", t, "panel de League")
    return {"ok": ok, "text": t}


def cyberhud(d):
    """Ajustes de CyberHUD. Las acciones van por órdenes, como todo lo demás."""
    if "ciudad" in d:
        return {"ciudades": hud.comun().geocode(str(d["ciudad"])[:80])}
    if d.get("abrir_arte"):
        os.startfile(hud.casa() / "art")
        return {"ok": True}
    hud.guardar_hud(d["cambios"])
    if modulos.MODULOS["cyberhud"].vivo():
        modulos.reiniciar("cyberhud")
    return {"ok": True}


def automatizar(d):
    f = {"crear": lambda: automatizaciones.crear(d["regla"]), "activar": lambda: automatizaciones.cambiar(d["id"], activa=bool(d["si"])),
         "borrar": lambda: automatizaciones.borrar(d["id"]), "pausar": lambda: set_config(automatizaciones_pausadas=bool(d["si"]))}[d["accion"]]()
    return {"ok": True, "regla": f}


def orden_tarea(d):
    """Tablero: crear, editar y mover. Lo que el agente haga después pasa por cerebro.ejecutar, como siempre."""
    a = d.get("accion")
    if a == "crear":
        return {"id": agentes.crear(d["datos"])}
    if a == "editar":
        agentes.editar(int(d["id"]), d["datos"])
    else:
        agentes.accion(int(d["id"]), a, str(d.get("texto", ""))[:4000])
    return {"ok": True}


def orden_objetivo(d):
    if d.get("accion") == "crear":
        return {"id": objetivos.crear(d["texto"], d.get("prioridad", 1), d.get("noche"), d.get("privado"))}
    return {"text": objetivos.control(int(d["id"]), d["accion"])}


def orden_noche(d):
    {"configurar": lambda: noche.configurar(d["datos"]), "empezar": lambda: noche.empezar(True), "detener": noche.detener}[d["accion"]]()
    return {"ok": True}


def orden_mejora(d):
    """El botón es la autorización del usuario; queda registrado como suyo."""
    h, args = {"proponer": ("proponer_mejora", {"archivo": d.get("archivo"), "objetivo": d.get("objetivo")})}.get(d["accion"], (d["accion"] + "_mejora", {"numero": d.get("id")}))
    if h not in ("proponer_mejora", "probar_mejora", "aplicar_mejora", "deshacer_mejora", "descartar_mejora"):
        raise ValueError("Acción desconocida.")
    r = cerebro.ejecutar(h, args, "panel de Mejoras", confirmado=True)
    return {"ok": r["ok"], "text": r["texto"]}


def orden_agente(d):
    if d.get("accion") == "borrar":
        agentes.borrar_agente(str(d["id"]))
        return {"ok": True}
    return {"id": agentes.guardar_agente(d["datos"])}


def orden_proveedor(d):
    if d.get("accion") == "borrar":
        proveedores.borrar_propio(str(d["id"]))
        return {"ok": True}
    return {"id": proveedores.guardar_propio(d["datos"])}


def leer_informe(nombre):
    f = (base_trabajo() / "informes" / nombre).resolve()
    if f.parent != (base_trabajo() / "informes").resolve() or f.suffix != ".md" or not f.is_file():
        raise ValueError("Ese informe no existe.")
    return {"texto": f.read_text(encoding="utf-8")}


# Lecturas con datos en la dirección: /api/tarea?id=3
LEER = {"/api/estudio_imagen": lambda q: estudio.imagen(q["id"], q["v"], q.get("cual", "vista")), "/api/dev_proyecto": lambda q: dev.detalle(int(q["id"])), "/api/centro": lambda q: {"version": bus.esperar(int(q.get("desde", -1))), **agentes.vista()}, "/api/version": lambda q: {"version": bus.esperar(int(q.get("desde", -1)))}, "/api/tarea": lambda q: agentes.detalle(int(q["id"])),
        "/api/conversacion": lambda q: memoria.historial(80, str(q.get("canal", ""))), "/api/informe": lambda q: leer_informe(q["nombre"]),
        "/api/actividad_viva": lambda q: [e for e in bus.recientes(300) if e["tipo"] not in RUIDO][:150]}
RUIDO = ("estado", "latido", "proceso_abre", "proceso_cierra")


def apagar():
    threading.Thread(target=lambda: (time.sleep(.3), tresd.cancelar(), estudio.cancelar(), dev.cerrar(), local.apagar("se cierra ULTRON"), modulos.parar_todos(), os._exit(0)), daemon=True).start()
    return {"ok": True}


def orden_estudio(d):
    """Todo lo que cambia algo pasa por el cerebro. Añadir una imagen solo guarda una copia."""
    a = d.get("accion")
    if a == "nueva":
        m = re.fullmatch(r"(?:data:[\w/+.-]*;base64,)?([A-Za-z0-9+/=]+)", str(d.get("datos", "")))
        if not m:
            raise ValueError("No recibí una imagen válida.")
        return {"ok": True, "text": f"Abrí «{estudio.nuevo(base64.b64decode(m[1]), d.get('nombre', ''))['nombre']}»."}
    if a == "elegir":
        return {"ok": True, "text": estudio.elegir(d["id"])}
    if a == "manual":
        args = {k: d[k] for k in ("tecnica", "invertir", "positivo", "negativo", "fuerza", "margen", "cantidad", "traducir", "lados", "ajustes") if k in d}
        if m := re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", str(d.get("mascara") or "")):
            args["mascara"] = estudio.pintada(base64.b64decode(m[1]))
        r = cerebro.ejecutar("imagen_manual", args, "orden directa")
        return {"ok": r["ok"], "text": r["texto"]}
    if a == "decir":
        nombre, args = estudio.entender(str(d["texto"])[:800])
        if nombre == "imagen_editar" and d.get("intensidad"):
            args["intensidad"] = float(d["intensidad"])
    elif a == "modelo":
        nombre, args = "imagen_modelo", {"nombre": str(d["modelo"])}
    elif a == "ia":
        nombre, args = "imagen_ia", {"cual": str(d["ia"])}
    else:
        nombre, args = {"version": "imagen_version", "guardar": "imagen_guardar", "cancelar": "imagen_cancelar", "abrir": "imagen_abrir"}[a], {"version": str(d["version"])} if a == "version" else {}
    r = cerebro.ejecutar(nombre, args, "orden directa")
    return {"ok": r["ok"], "text": r["texto"]}


def widget():
    """Resumen para el widget del iPhone. Solo cifras y estados: viaja sin cifrar por la red de casa, así que no lleva mensajes ni nombres."""
    import psutil
    c, r, v = config(), estudio.recursos(), modulos.MODULOS
    lol, wsp = v["league"].vista(), v["overlay"].vista()
    ia, t = local.estado(), estudio.TRABAJO
    pend = sorted(x["due"] for x in load("recordatorios.json", []))
    haciendo = f"Editando una imagen, {t['pct']} %" if t["fase"] == "editando" else "Editando una imagen" if t["fase"] else "Creando un modelo 3D" if tresd.TRABAJO["fase"] else \
        "Atendiendo una orden" if cerebro.TURNO.locked() else next((f"{x['agente'].capitalize()}: tarea en curso" for x in agentes.listar(8) if x["estado"] == "en curso"), "")
    s = stats()
    return {"version": VERSION, "ts": time.time(), "parada": c["parada"], "perfil": avisos.PERFILES[c["perfil"]]["nombre"], "jugando": contexto.ESTADO["jugando"], "haciendo": haciendo,
            "cpu": s["cpu"], "ram": s["ram"], "ram_libre_gb": round((r["ram_total"] - r["ram_usada"]) / 2 ** 30, 1), "gpu": r["gpu"], "gpu_temp": r["gpu_temp"], "vram": round(100 * r["vram_usada"] / r["vram_total"]) if r["vram_total"] else None,
            "disco_libre_gb": s["free_gb"], "bateria": s["battery"], "encendido_h": round((time.time() - psutil.boot_time()) / 3600, 1), "ia": "Encendida" if ia["viva"] else "En reposo" if ia["ok"] else "No disponible",
            "league": lol["estado"] if lol["activo"] else "apagado", "mensajes": sum((wsp["datos"].get("sinLeer") or {}).values()) if wsp["estado"] == "conectado" else None,
            "modulos": sum(1 for m in v.values() if m.vista()["estado"] == "conectado"), "modulos_total": len(v), "auriculares": next((a["bateria"] for a in auriculares.vista()["lista"] if a["bateria"] is not None), None), "recordatorio": pend[0] if pend else None}


def ventana(d):
    """La aplicación de escritorio cuenta lo que hay de verdad: qué suena y en qué direcciones escucha para el celular."""
    if isinstance(d.get("musica"), dict):
        musica.recibir(d["musica"])
    if isinstance(d.get("red"), dict):
        movil.red(d["red"])
    return {"ok": True}


def orden_modelos(d):
    nombre, args = {"instalar": ("instalar_modelos", {"paquete": str(d.get("paquete"))}), "pausar": ("pausar_modelos", {}), "carpeta": ("carpeta_modelos", {"ruta": str(d.get("ruta", ""))[:240]})}[d.get("accion")]
    r = cerebro.ejecutar(nombre, args, "orden directa")
    return {"ok": r["ok"], "text": r["texto"]}


GET = {"/api/modelos": modelos.vista, "/api/state": estado, "/api/movil": movil.vista, "/api/auto": autoconocimiento.vista, "/api/memoria": memoria.listar, "/api/actividad": memoria.actividad, "/api/exportar": memoria.exportar,
       "/api/historial": lambda: memoria.historial(30), "/api/diagnostico": diagnostico.informe, "/api/eventos": bus.recientes,
       "/api/avisos": lambda: avisos.listar(80), "/api/automatizaciones": lambda: {
           "reglas": automatizaciones.todas(), "acciones": [{"id": k, "texto": v["esquema"]["description"], "props": v["esquema"]["input_schema"]["properties"]}
                                                           for k, v in cerebro.catalogo().items() if not v["solo_usuario"]]},
       "/api/agentes": lambda: {"agentes": [{"id": k, **{x: v[x] for x in ("nombre", "objetivo", "herramientas")}} for k, v in agentes.AGENTES.items()],
                                "tareas": agentes.listar()},
       "/api/uso": memoria.uso_origen, "/api/dev": dev.vista, "/api/noche": noche.vista, "/api/mejoras": lambda: {"mejoras": mejora.listar(), "editables": mejora.EDITABLES},
       "/api/analisis": lambda: {"codigo": mejora.analizar(), "fallos": mejora.fallos_repetidos()}, "/api/permitidas": lambda: [{"id": k, "texto": v["esquema"]["description"]} for k, v in agentes.permitidas().items()], "/api/modelos3d": tresd.lista, "/api/estudio": estudio.vista, "/api/widget": widget, "/api/pulso": cerebro.pulso, "/api/cyberhud": lambda: hud.ajustes_hud(), "/api/catalogo_league": lambda: modulos.MODULOS["league"].catalogo}
POST = {"/api/modelos": orden_modelos, "/api/estudio": orden_estudio, "/api/ventana": ventana, "/api/movil": movil.ajustar, "/api/auto": lambda d: autoconocimiento.vista(bool(d.get("buscar"))), "/api/command": lambda d: cerebro.atender(str(d.get("text", ""))[:8000], d.get("imagen")), "/api/confirm": lambda d: {"text": cerebro.confirmar(str(d.get("key")))},
        "/api/detener": lambda d: cerebro.detener() or {"ok": True}, "/api/parada": lambda d: cerebro.parada(d.get("activa")) or {"ok": True},
        "/api/config": configurar, "/api/probar": probar, "/api/memoria": editar_memoria, "/api/modulo": gestionar_modulo, "/api/league": league, "/api/cyberhud": cyberhud,
        "/api/perfil": lambda d: {"text": avisos.cambiar_perfil(d["perfil"])}, "/api/aviso_leido": lambda d: avisos.leer(d.get("id")) or {"ok": True},
        "/api/automatizacion": automatizar, "/api/tarea": lambda d: orden_tarea(d) if "accion" in d else {"id": agentes.encargar(d["agente"], d["encargo"])},
        "/api/objetivo": orden_objetivo, "/api/noche": orden_noche, "/api/mejora": orden_mejora, "/api/agente": orden_agente, "/api/proveedor": orden_proveedor,
        "/api/dev": dev.orden, "/api/conversar": lambda d: cerebro.conversar(str(d["canal"]), str(d["texto"])[:8000]),
        "/api/tarea_cancelar": lambda d: agentes.cancelar(int(d["id"])) or {"ok": True}, "/api/abrir3d": lambda d: cerebro.ejecutar("abrir_3d", {"nombre": str(d["nombre"])}, "panel de IA"), "/api/informe": lambda d: {"text": diagnostico.guardar()},
        "/api/voz_descargar": lambda d: voz.descargar(d["modelo"]) or {"ok": True}, "/api/apagar": lambda d: apagar()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, kind="application/json", code=200):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {"Content-Type": kind + "; charset=utf-8", "Content-Length": str(len(raw)), "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": CSP}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def llave(self):
        return TOKEN

    def allowed(self, api=True):
        host = self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        if aislado.es_ajeno(self.client_address[1]):  # un programa del proyecto no puede hacerse pasar por el usuario
            return False
        return host and (not api or secrets.compare_digest(self.headers.get("X-Tron", ""), TOKEN))

    def do_GET(self):
        ruta = self.path.split("?")[0]
        if not self.allowed(ruta.startswith("/api/")):
            return self.reply({"error": "no permitido"}, code=403)
        if ruta == "/salud":
            return self.reply({"programa": "ultron", "version": VERSION})
        if ruta in GET:
            return self.reply(GET[ruta]())
        if ruta in LEER:
            try:
                return self.reply(LEER[ruta](dict(parse_qsl(urlsplit(self.path).query))))
            except (KeyError, ValueError) as e:
                return self.reply({"error": str(e)}, code=400)
        f = (UI / (ruta.lstrip("/") or "index.html")).resolve()
        if f.is_relative_to(UI.resolve()) and f.is_file() and f.suffix in TIPOS:
            raw = f.read_bytes()
            return self.reply(raw.replace(b"__TOKEN__", self.llave().encode()) if f.name == "index.html" else raw, TIPOS[f.suffix])
        self.reply({"error": "no existe"}, code=404)

    def do_POST(self):
        modulo = self.path == "/bus/evento"
        if not self.allowed(not modulo):
            return self.reply({"error": "no permitido"}, code=403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= (2_100_000 if self.path == "/api/voz" else 10_000 if modulo else 11_000_000 if self.path == "/api/command" else 35_000_000 if self.path == "/api/estudio" else 100_000):
                return self.reply({"error": "demasiado grande"}, code=413)
            raw = self.rfile.read(size)
            if self.path == "/api/voz":
                t = voz.transcribir(raw)
                return self.reply({"texto": t, "orden": voz.orden(t)})
            d = json.loads(raw or b"{}")
            if modulo:
                r = modulos.recibir(self.headers.get("X-Modulo-Token"), d)
                return self.reply({"ok": True, "jugando": contexto.ESTADO["jugando"], **(r or {})})
            if self.path not in POST:
                return self.reply({"error": "no existe"}, code=404)
            if not isinstance(d, dict):
                raise ValueError("se esperaba un objeto")
            self.reply(POST[self.path](d))
        except PermissionError:
            self.reply({"error": "no permitido"}, code=403)
        except KeyError as e:
            self.reply({"error": f"Falta un dato: {e}"}, code=400)
        except (ValueError, TypeError, RuntimeError) as e:
            self.reply({"error": str(e)}, code=400)


class Celular(Handler):
    """La misma interfaz para un celular emparejado, por otro puerto y con menos permisos. Nunca recibe la llave del PC."""
    timeout = 60

    def llave(self):
        return movil.anti(movil.llave_de(self.headers.get("Cookie")))

    def entra(self):
        return movil.activo() and movil.host_valido(self.headers.get("Host"), movil.PUERTO) and not aislado.es_ajeno(self.client_address[1])

    def allowed(self, api=True):
        return bool(self.entra() and movil.dispositivo(self.headers.get("Cookie")) and (not api or secrets.compare_digest(self.headers.get("X-Tron", "").encode(), self.llave().encode())))

    def do_GET(self):
        ruta = self.path.split("?")[0]
        if not self.entra():
            return self.reply({"error": "no permitido"}, code=403)
        if ruta == "/api/widget" and movil.dispositivo(self.headers.get("X-Widget"), "widget"):
            return self.reply(widget())
        if not movil.dispositivo(self.headers.get("Cookie")):  # sin emparejar solo ve la página del código
            f = {"/": "movil.html", "/movil.js": "movil.js", "/movil.css": "movil.css", "/icono.png": "icono.png"}.get(ruta)
            return self.reply((UI / f).read_bytes(), TIPOS[Path(f).suffix]) if f else self.reply({"error": "no permitido"}, code=403)
        if ruta.startswith("/api/") and ruta not in movil.LEER:
            return self.reply({"error": "Eso solo se puede ver desde el PC."}, code=400)
        if ruta in ("/", "/index.html"):
            t = (UI / "index.html").read_bytes().replace(b"__TOKEN__", self.llave().encode()).replace(b'<html lang="es">', b'<html lang="es" class="movil">')
            return self.reply(t, "text/html")
        super().do_GET()

    def do_POST(self):
        self.close_connection = True
        if not self.entra():
            return self.reply({"error": "no permitido"}, code=403)
        if self.path == "/emparejar":
            try:
                size = int(self.headers.get("Content-Length", 0))
                d = json.loads(self.rfile.read(size)) if 0 < size < 1000 and "json" in self.headers.get("Content-Type", "") else {}
                if d.get("widget") is True:   # la guarda Scriptable en el llavero del iPhone
                    return self.reply({"llave": movil.emparejar(d.get("codigo"), d.get("nombre"), "widget")})
                self.cookie = f"ultron={movil.emparejar(d.get('codigo'), d.get('nombre'))}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict"
            except (ValueError, AttributeError) as e:
                return self.reply({"error": str(e) if type(e) is ValueError else "No entendí el código."}, code=400)
            return self.reply({"ok": True})
        if self.path not in movil.HACER:
            return self.reply({"error": "Eso solo se puede hacer desde el PC."}, code=400)
        cerebro.REMOTO.celular = True
        try:
            super().do_POST()
        finally:
            cerebro.REMOTO.celular = False

    def end_headers(self):
        if getattr(self, "cookie", None):
            self.send_header("Set-Cookie", self.cookie)
            self.cookie = None
        super().end_headers()


class Server(ThreadingHTTPServer):
    allow_reuse_address = not WIN
    daemon_threads = True


def open_window(url):
    if WIN:
        for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            for exe in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                p = Path(os.environ.get(root, "")) / exe
                if p.is_file():
                    subprocess.Popen([str(p), f"--app={url}", "--start-maximized"])
                    return
    webbrowser.open(url)


def importar_anterior():
    """Primera vez que se abre la app instalada: trae los datos de la versión 1, en Documentos/1Tron, sin tocar los originales."""
    vieja = Path.home() / "Documents" / "1Tron" / "datos"
    if (DATA / "config.json").exists() or (DATA / "memoria.db").exists() or not vieja.is_dir() or vieja.resolve() == DATA.resolve():
        return
    for f in ("config.json", "memoria.db", "notas.json", "recordatorios.json"):
        if (vieja / f).is_file():
            (DATA / f).write_bytes((vieja / f).read_bytes())


def main():
    global PORT
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        print("ULTRON ya parece estar en marcha.")
        if "--sin-ventana" not in sys.argv:
            open_window(url)
        return 3
    os.environ["ULTRON_URL"] = url.rstrip("/")
    importar_anterior()
    memoria.iniciar()
    seguridad.migrar()
    bus.iniciar()
    avisos.iniciar()
    save("nucleo.json", {"pid": os.getpid(), "puerto": PORT, "token": TOKEN})
    try:
        memoria.copia()
    except Exception as e:
        avisos.avisar("No pude hacer la copia de la memoria", str(e), "alta")
    modulos.descubrir()
    for f in (cpu_loop, bus.bucle, recordatorios):
        threading.Thread(target=f, daemon=True).start()
    modulos.arrancar_todos()
    contexto.iniciar()
    local.iniciar()
    proveedores.cargar_propios()
    objetivos.preparar()
    dev.preparar()
    noche.preparar()
    mejora.al_arrancar()
    agentes.iniciar()
    automatizaciones.iniciar()
    if "--sin-ventana" not in sys.argv:
        threading.Timer(.6, open_window, [url]).start()
    try:  # solo en este PC: a la red de casa lo saca la aplicación, si el usuario lo activa
        threading.Thread(target=Server(("127.0.0.1", movil.PUERTO), Celular).serve_forever, daemon=True).start()
    except OSError:
        avisos.avisar("El acceso desde el celular no está disponible", f"Otro programa usa el puerto {movil.PUERTO}.", "normal", "movil")
    print("Núcleo de ULTRON en línea.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        local.apagar()
        modulos.parar_todos()
    return 0


if __name__ == "__main__":
    sys.exit(main())
