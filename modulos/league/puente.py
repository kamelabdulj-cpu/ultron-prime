"""Puente LoL: controla el cliente de League desde el celular o desde Ultron.

    python puente.py            uso normal
    python puente.py --demo     partida simulada, sin abrir League
"""
import argparse
import asyncio
import hmac
import io
import json
import secrets
import socket
import sys
import time
from pathlib import Path
from urllib.parse import quote

import aiohttp
from aiohttp import web

import recomendador
from lcu import LCU, ErrorLCU

RAIZ = Path(__file__).parent
ROLES = recomendador.ROLES
COLAS = {420: "Clasificatoria solo/dúo", 440: "Clasificatoria flexible", 400: "Normal (draft)",
         480: "Swiftplay", 450: "ARAM"}
CON_ROLES = {420, 440, 400}


def leer(ruta, defecto):
    try:
        return json.loads(ruta.read_text("utf-8"))
    except FileNotFoundError:
        return defecto


def guardar(ruta, datos):
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(ruta)


class Invalido(Exception):
    """La peticion no tiene sentido ahora mismo."""


class Puente:
    def __init__(self, datos, lockfile=None):
        datos.mkdir(exist_ok=True)
        self.dir = datos
        self.lcu = LCU(lockfile)
        self.token = self._token()
        self.ajustes = {"pool": {}, "bans": {}, "counters": {}, "avisos": False,
                        "tema_ntfy": "lol-" + secrets.token_hex(10)}
        self.ajustes.update(leer(datos / "ajustes.json", {}))
        self.historial = {p["id"]: p for p in leer(datos / "historial.json", [])}
        self.campeones, self.maestria = {}, {}
        self.iconos = {}
        self.pantallas = set()
        self.borradores = {}
        self.disponibles = {"pick": set(), "ban": set()}
        self.reloj = (None, 0)
        self.pendientes = set()
        self.despierta = asyncio.Event()
        self.tareas = set()
        self.avisado = None
        self.estado = self._vacio()

    def _token(self):
        f = self.dir / "token.txt"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(24))
        return f.read_text().strip()

    @staticmethod
    def _vacio():
        return {"conectado": False, "fase": "None", "yo": None, "sala": None, "aceptar": None,
                "seleccion": None, "chats": [], "invitaciones": [], "borradores": {}}

    def lanzar(self, corrutina):
        t = asyncio.create_task(corrutina)
        self.tareas.add(t)
        t.add_done_callback(self.tareas.discard)

    # ---------- eventos del cliente ----------
    async def al_conectar(self):
        self.estado = self._vacio()
        self.estado["conectado"] = True
        self.reloj = (None, 0)
        print("Conectado al cliente de League.")
        self.pendientes |= {"base", "fase", "sala", "aceptar", "seleccion", "chats", "invitaciones"}
        self.despierta.set()

    async def al_cerrar(self):
        self.estado = self._vacio()
        print("El cliente de League se cerró. Esperando...")
        await self.difundir()

    def al_evento(self, uri, _datos):
        for prefijo, parte in (
            ("/lol-gameflow/v1/gameflow-phase", "fase"),
            ("/lol-lobby/v2/lobby", "sala"),
            ("/lol-lobby/v2/received-invitations", "invitaciones"),
            ("/lol-matchmaking/v1/ready-check", "aceptar"),
            ("/lol-champ-select/v1/session", "seleccion"),
            ("/lol-champ-select/v1/pickable-champion-ids", "seleccion"),
            ("/lol-champ-select/v1/bannable-champion-ids", "seleccion"),
            ("/lol-chat/v1/conversations", "chats"),
            ("/lol-summoner/v1/current-summoner", "base"),
        ):
            if uri.startswith(prefijo):
                self.pendientes.add(parte)
                self.despierta.set()
                return

    async def actualizar(self):
        """Junta rafagas de eventos y refresca solo lo que cambio."""
        while True:
            await self.despierta.wait()
            await asyncio.sleep(0.05)
            self.despierta.clear()
            partes, self.pendientes = self.pendientes, set()
            try:
                if "base" in partes:
                    await self._base()
                for p in ("fase", "sala", "aceptar", "seleccion", "chats", "invitaciones"):
                    if p in partes and self.lcu.conectado:
                        await getattr(self, "_" + p)()
            except Exception as e:  # un dato raro no debe tumbar el puente
                print(f"Aviso: no pude leer {', '.join(partes)}: {e!r}", file=sys.stderr)
            await self.difundir()

    async def _base(self):
        yo = await self.lcu.get("/lol-summoner/v1/current-summoner")
        if not yo or not yo.get("puuid"):
            # El cliente sigue iniciando sesion; reintenta.
            async def luego():
                await asyncio.sleep(3)
                self.pendientes.add("base")
                self.despierta.set()
            self.lanzar(luego())
            return
        self.estado["yo"] = {"nombre": yo.get("gameName") or yo.get("displayName"),
                             "nivel": yo.get("summonerLevel")}
        if not self.campeones:
            lista = await self.lcu.get("/lol-game-data/assets/v1/champion-summary.json", [])
            self.campeones = {
                c["id"]: {"nombre": c["name"], "clases": c.get("roles", []), "dano": None}
                for c in lista if 0 < c["id"] < 3000
            }
            self.lanzar(self._danos())
        m = await self.lcu.get("/lol-champion-mastery/v1/local-player/champion-mastery", [])
        self.maestria = {x["championId"]: x["championPoints"] for x in m or []}
        self.lanzar(self._leer_historial(yo["puuid"]))

    async def _danos(self):
        tipos = {"kPhysical": "fisico", "kMagic": "magico", "kMixed": "mixto"}
        for c in list(self.campeones):
            d = await self.lcu.get(f"/lol-game-data/assets/v1/champions/{c}.json", {})
            tipo = (d.get("tacticalInfo") or {}).get("damageType")
            self.campeones[c]["dano"] = tipos.get(tipo)

    async def _leer_historial(self, puuid):
        """Guarda solo campeones y resultado; nunca datos de otros jugadores."""
        r = await self.lcu.get("/lol-match-history/v1/products/lol/current-summoner/matches"
                               "?begIndex=0&endIndex=40", {})
        nuevas = 0
        for g in ((r or {}).get("games") or {}).get("games", []):
            gid = g.get("gameId")
            if gid in self.historial or g.get("queueId") not in CON_ROLES | {480, 490, 430}:
                continue
            d = await self.lcu.get(f"/lol-match-history/v1/games/{gid}")
            if not d:
                continue
            mio = next((i["participantId"] for i in d.get("participantIdentities", [])
                        if (i.get("player") or {}).get("puuid") == puuid), None)
            yo = next((p for p in d.get("participants", []) if p["participantId"] == mio), None)
            if not yo or d.get("gameDuration", 0) < 300:
                continue
            self.historial[gid] = {
                "id": gid, "yo": yo["championId"], "gano": int(yo["stats"]["win"]),
                "rivales": [p["championId"] for p in d["participants"] if p["teamId"] != yo["teamId"]],
            }
            nuevas += 1
        if nuevas:
            guardar(self.dir / "historial.json", list(self.historial.values()))
            self.pendientes.add("seleccion")
            self.despierta.set()

    async def _fase(self):
        antes = self.estado["fase"]
        self.estado["fase"] = await self.lcu.get("/lol-gameflow/v1/gameflow-phase", "None")
        if antes != self.estado["fase"]:
            self.pendientes |= {"aceptar", "seleccion", "sala"}
            if self.estado["fase"] == "EndOfGame":
                self.pendientes.add("base")
            self.despierta.set()

    async def _sala(self):
        s = await self.lcu.get("/lol-lobby/v2/lobby")
        if not s:
            self.estado["sala"] = None
            return
        cola = (s.get("gameConfig") or {}).get("queueId")
        yo = s.get("localMember") or {}
        self.estado["sala"] = {
            "cola": cola, "nombre": COLAS.get(cola, "Otro modo"), "jugadores": len(s.get("members", [])),
            "puede_buscar": bool(s.get("canStartActivity")), "lider": bool(yo.get("isLeader")),
            "roles": [yo.get("firstPositionPreference"), yo.get("secondPositionPreference")]
            if cola in CON_ROLES else None,
        }

    async def _aceptar(self):
        r = await self.lcu.get("/lol-matchmaking/v1/ready-check")
        if not r or r.get("state") != "InProgress":
            self.estado["aceptar"] = None
            if self.avisado == "aceptar":
                self.avisado = None
            return
        self.estado["aceptar"] = {"respuesta": r.get("playerResponse", "None"), "segundos": r.get("timer", 0)}
        self.avisar("aceptar", "Partida encontrada", "Ábreme para aceptar o rechazar")

    async def _invitaciones(self):
        r = await self.lcu.get("/lol-lobby/v2/received-invitations", [])
        self.estado["invitaciones"] = [
            {"id": i["invitationId"], "de": i.get("fromSummonerName") or "Un amigo"}
            for i in r or [] if i.get("state") == "Pending"]

    async def _seleccion(self):
        s = await self.lcu.get("/lol-champ-select/v1/session")
        if not s:
            self.estado["seleccion"] = None
            if self.avisado and self.avisado != "aceptar":
                self.avisado = None
            return
        pick = await self.lcu.get("/lol-champ-select/v1/pickable-champion-ids", [])
        ban = await self.lcu.get("/lol-champ-select/v1/bannable-champion-ids", [])
        celda = s["localPlayerCellId"]
        acciones = [a for grupo in s.get("actions", []) for a in grupo]
        mias = [a for a in acciones if a["actorCellId"] == celda and not a["completed"]]
        turno = next((a for a in mias if a.get("isInProgress") and a["type"] in ("pick", "ban")), None)
        espera = next((a for a in mias if a["type"] == "pick"), None)
        t = s.get("timer") or {}
        marca = (t.get("phase"), t.get("internalNowInEpochMs"), t.get("adjustedTimeLeftInPhase"))
        if marca != self.reloj[0]:
            self.reloj = (marca, time.monotonic() + t.get("adjustedTimeLeftInPhase", 0) / 1000)

        activos = {a["actorCellId"]: a["type"] for a in acciones if a.get("isInProgress") and not a["completed"]}
        fijos = {a["actorCellId"] for a in acciones if a["type"] == "pick" and a["completed"]}

        def jugador(p):
            # Riot oculta los nombres en seleccion; aqui solo se muestran roles.
            return {"rol": p.get("assignedPosition") or "", "campeon": p.get("championId") or 0,
                    "intencion": p.get("championPickIntent") or 0, "yo": p["cellId"] == celda,
                    "fijo": p["cellId"] in fijos, "turno": activos.get(p["cellId"])}

        equipo = [jugador(p) for p in s.get("myTeam", [])]
        rival = [jugador(p) for p in s.get("theirTeam", [])]
        baneados = {"equipo": [], "rival": []}
        aliadas = {p["cellId"] for p in s.get("myTeam", [])}
        for a in acciones:
            if a["type"] == "ban" and a["completed"] and a["championId"] > 0:
                baneados["equipo" if a["actorCellId"] in aliadas else "rival"].append(a["championId"])
        todos_ban = set(baneados["equipo"] + baneados["rival"])
        ocupados = {p["campeon"] for p in rival} | {p["campeon"] for p in equipo if not p["yo"] and p["fijo"]}
        self.disponibles = {"pick": set(pick or []) - todos_ban - ocupados, "ban": set(ban or []) - todos_ban}
        yo = next((p for p in equipo if p["yo"]), {"rol": "", "campeon": 0})
        aliados = [p["campeon"] or p["intencion"] for p in equipo if not p["yo"] and (p["campeon"] or p["intencion"])]
        rivales = [p["campeon"] for p in rival if p["campeon"]]
        hist = list(self.historial.values())
        hay_ban = any(a["type"] == "ban" for a in mias)
        self.estado["seleccion"] = {
            "momento": t.get("phase"), "turno": turno["type"] if turno else None,
            "marcado": (turno or espera or {}).get("championId", 0), "puede_mostrar": bool(espera),
            "rol": yo["rol"], "mi_campeon": yo["campeon"], "equipo": equipo, "rival": rival, "bans": baneados,
            "banca": [c["championId"] for c in s.get("benchChampions", [])] if s.get("benchEnabled") else [],
            "disponibles": {k: sorted(v) for k, v in self.disponibles.items()},
            "recomendados": {
                "pick": recomendador.picks(yo["rol"], self.ajustes, hist, self.maestria, self.campeones,
                                           aliados, rivales, self.disponibles["pick"]) if espera else [],
                "ban": recomendador.bans(yo["rol"], self.ajustes, hist, self.campeones, set(aliados),
                                         self.disponibles["ban"]) if hay_ban else [],
            },
        }
        if turno:
            self.avisar(f"turno-{turno['id']}", "Es tu turno",
                        "Te toca banear" if turno["type"] == "ban" else "Te toca elegir campeón")

    async def _chats(self):
        lista = []
        for c in await self.lcu.get("/lol-chat/v1/conversations", []) or []:
            if c.get("type") not in ("chat", "championSelect"):
                continue
            sel = c["type"] == "championSelect"
            u = c.get("lastMessage") or {}
            lista.append({"id": c["id"], "nombre": "Chat de selección" if sel else c.get("gameName") or c.get("name") or "Amigo",
                          "tipo": "seleccion" if sel else "amigo", "sin_leer": c.get("unreadMessageCount", 0),
                          "ultimo": u.get("body", "") if u.get("type", "chat") != "system" else "",
                          "cuando": u.get("timestamp", "")})
        self.estado["chats"] = sorted(lista, key=lambda c: c["cuando"] or "", reverse=True)

    # ---------- salida ----------
    def foto(self):
        e = dict(self.estado)
        e["borradores"] = self.borradores
        if e["seleccion"]:
            e["seleccion"] = {**e["seleccion"], "restante": max(0, round(self.reloj[1] - time.monotonic(), 1))}
        return e

    async def difundir(self):
        texto = json.dumps({"tipo": "estado", "estado": self.foto()}, ensure_ascii=False)
        for ws in list(self.pantallas):
            try:
                await asyncio.wait_for(ws.send_str(texto), 3)
            except (ConnectionError, RuntimeError, asyncio.TimeoutError):
                self.pantallas.discard(ws)

    def avisar(self, clave, titulo, texto):
        """Notificacion push opcional por ntfy.sh. No envia datos personales."""
        if self.avisado == clave:
            return
        self.avisado = clave
        if self.ajustes["avisos"]:
            self.lanzar(self._ntfy(titulo, texto))

    async def _ntfy(self, titulo, texto):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
                async with s.post("https://ntfy.sh/", json={"topic": self.ajustes["tema_ntfy"], "title": titulo,
                                                              "message": texto, "priority": 5}) as r:
                    r.raise_for_status()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            print(f"Aviso: no se pudo enviar la notificación: {e!r}", file=sys.stderr)

    # ---------- acciones ----------
    async def _accion(self, tipo=None):
        s = await self.lcu.pedir("GET", "/lol-champ-select/v1/session")
        mias = [a for g in s["actions"] for a in g
                if a["actorCellId"] == s["localPlayerCellId"] and not a["completed"]]
        if tipo:
            a = next((a for a in mias if a.get("isInProgress") and a["type"] == tipo), None)
            if not a:
                raise Invalido("Ahora no te toca " + ("banear" if tipo == "ban" else "elegir"))
            return a
        a = next((a for a in mias if a.get("isInProgress") and a["type"] in ("pick", "ban")), None)
        a = a or next((a for a in mias if a["type"] == "pick"), None)
        if not a:
            raise Invalido("No tienes nada pendiente por elegir")
        return a

    def _campeon(self, d, tipo=None):
        c = d.get("campeon")
        if isinstance(c, str):  # Ultron puede mandar el nombre
            plano = lambda x: "".join(ch for ch in x.lower() if ch.isalnum())
            c = next((i for i, x in self.campeones.items() if plano(x["nombre"]) == plano(c)), None)
        if not isinstance(c, int) or c not in self.campeones:
            raise Invalido("No reconozco ese campeón")
        if tipo and c not in self.disponibles[tipo]:
            raise Invalido(f"{self.campeones[c]['nombre']} no está disponible")
        return c

    async def marcar(self, d):
        a = await self._accion()
        c = self._campeon(d, a["type"])
        await self.lcu.pedir("PATCH", f"/lol-champ-select/v1/session/actions/{a['id']}", {"championId": c})

    async def confirmar(self, d):
        # `tipo` es obligatorio: si el turno cambio de ban a pick, no se confirma lo equivocado.
        if d.get("tipo") not in ("pick", "ban"):
            raise Invalido("Falta indicar si es pick o ban")
        a = await self._accion(d["tipo"])
        c = self._campeon(d, d["tipo"])
        await self.lcu.pedir("PATCH", f"/lol-champ-select/v1/session/actions/{a['id']}",
                             {"championId": c, "completed": True})

    async def banca(self, d):
        await self.lcu.pedir("POST", f"/lol-champ-select/v1/session/bench/swap/{self._campeon(d)}")

    async def aceptar(self, d):
        si = d.get("aceptar")
        if not isinstance(si, bool):
            raise Invalido("Falta indicar aceptar: true o false")
        await self.lcu.pedir("POST", "/lol-matchmaking/v1/ready-check/" + ("accept" if si else "decline"))

    async def crear_sala(self, d):
        if d.get("cola") not in COLAS:
            raise Invalido("Modo de juego desconocido")
        await self.lcu.pedir("POST", "/lol-lobby/v2/lobby", {"queueId": d["cola"]})

    async def salir_sala(self, d):
        await self.lcu.pedir("DELETE", "/lol-lobby/v2/lobby")

    async def roles(self, d):
        r = d.get("roles")
        validos = {x.upper() for x in ROLES} | {"FILL", "UNSELECTED"}
        if not isinstance(r, list) or len(r) != 2 or not all(x in validos for x in r):
            raise Invalido("Roles no válidos")
        await self.lcu.pedir("PUT", "/lol-lobby/v2/lobby/members/localMember/position-preferences",
                             {"firstPreference": r[0], "secondPreference": r[1]})

    async def buscar(self, d):
        if not isinstance(d.get("buscar"), bool):
            raise Invalido("Falta indicar buscar: true o false")
        await self.lcu.pedir("POST" if d["buscar"] else "DELETE", "/lol-lobby/v2/lobby/matchmaking/search")

    async def invitacion(self, d):
        if d.get("id") not in [i["id"] for i in self.estado["invitaciones"]] or not isinstance(d.get("aceptar"), bool):
            raise Invalido("Esa invitación ya no existe")
        await self.lcu.pedir("POST", f"/lol-lobby/v2/received-invitations/{quote(d['id'], safe='')}/"
                             + ("accept" if d["aceptar"] else "decline"))

    def _chat(self, cid):
        c = next((c for c in self.estado["chats"] if c["id"] == cid), None)
        if not c:
            raise Invalido("Esa conversación ya no existe")
        return c

    async def mensajes(self, cid):
        c = self._chat(cid)
        yo = await self.lcu.pedir("GET", "/lol-summoner/v1/current-summoner")
        r = await self.lcu.pedir("GET", f"/lol-chat/v1/conversations/{quote(cid, safe='')}/messages")
        otro = "Aliado" if c["tipo"] == "seleccion" else c["nombre"]
        return [{"mio": m.get("fromSummonerId") == yo["summonerId"], "texto": m["body"], "cuando": m.get("timestamp", ""),
                 "de": otro} for m in r or [] if m.get("type") != "system" and m.get("body")]

    @staticmethod
    def _texto(d):
        t = d.get("texto")
        if not isinstance(t, str) or not t.strip() or len(t) > 1000:
            raise Invalido("Escribe un mensaje de hasta 1000 caracteres")
        return t.strip()

    async def enviar(self, d):
        self._chat(d.get("id"))
        await self.lcu.pedir("POST", f"/lol-chat/v1/conversations/{quote(d['id'], safe='')}/messages",
                             {"body": self._texto(d), "type": "chat"})
        self.borradores.pop(d["id"], None)
        await self.difundir()

    async def borrador(self, d):
        """Ultron propone una respuesta; aparece en el celular y tu decides enviarla."""
        self._chat(d.get("id"))
        self.borradores[d["id"]] = self._texto(d)
        await self.difundir()

    async def descartar(self, d):
        self.borradores.pop(d.get("id"), None)
        await self.difundir()

    async def cambiar_ajustes(self, d):
        nuevo = dict(self.ajustes)
        ids = lambda x: isinstance(x, list) and all(isinstance(i, int) for i in x)
        for k in ("pool", "bans", "counters"):
            if k in d:
                if not isinstance(d[k], dict) or not all(ids(v) for v in d[k].values()):
                    raise Invalido("Lista de campeones no válida")
                nuevo[k] = d[k]
        if "avisos" in d:
            nuevo["avisos"] = bool(d["avisos"])
        self.ajustes = nuevo
        guardar(self.dir / "ajustes.json", nuevo)
        self.pendientes.add("seleccion")
        self.despierta.set()

    # ---------- servidor ----------
    def app(self):
        @web.middleware
        async def filtro(request, handler):
            if request.path.startswith("/api/"):
                dado = request.headers.get("Authorization", "").removeprefix("Bearer ")
                if not hmac.compare_digest(dado.encode(), self.token.encode()):
                    return web.json_response({"error": "Token incorrecto"}, status=401)
            try:
                r = await handler(request)
            except Invalido as e:
                return web.json_response({"error": str(e)}, status=409)
            except ErrorLCU as e:
                return web.json_response({"error": str(e)}, status=503 if e.estado == 503 else 502)
            return r

        app = web.Application(middlewares=[filtro], client_max_size=256 * 1024)
        acciones = {
            "aceptar": self.aceptar, "marcar": self.marcar, "confirmar": self.confirmar, "banca": self.banca,
            "sala": self.crear_sala, "salir": self.salir_sala, "roles": self.roles, "buscar": self.buscar,
            "invitacion": self.invitacion, "mensaje": self.enviar, "borrador": self.borrador,
            "descartar": self.descartar, "ajustes": self.cambiar_ajustes,
        }

        def ruta(fn):
            async def manejar(req):
                try:
                    d = await req.json() if req.can_read_body else {}
                except ValueError:
                    d = None
                if not isinstance(d, dict):
                    raise Invalido("Se esperaba un objeto JSON")
                await fn(d)
                return web.json_response({"ok": True})
            return manejar

        for nombre, fn in acciones.items():
            app.router.add_post("/api/" + nombre, ruta(fn))

        async def estado(_):
            return web.json_response(self.foto())

        async def catalogo(_):
            return web.json_response({"campeones": {str(k): v["nombre"] for k, v in self.campeones.items()},
                                      "ajustes": self.ajustes, "colas": {str(k): v for k, v in COLAS.items()}})

        async def mensajes(req):
            return web.json_response(await self.mensajes(req.query.get("id")))

        async def icono(req):
            c = int(req.match_info["id"])
            if c not in self.campeones:
                raise web.HTTPNotFound()
            if c not in self.iconos:
                self.iconos[c] = await self.lcu.pedir("GET", f"/lol-game-data/assets/v1/champion-icons/{c}.png", crudo=True)
            return web.Response(body=self.iconos[c], content_type="image/png",
                                headers={"Cache-Control": "max-age=604800"})

        async def pagina(_):
            return web.FileResponse(RAIZ / "web" / "index.html", headers={
                "Cache-Control": "no-cache", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})

        async def eventos(req):
            ws = web.WebSocketResponse(heartbeat=15)
            await ws.prepare(req)
            try:
                hola = await ws.receive_json(timeout=5)
                ok = hmac.compare_digest(str(hola.get("token", "")).encode(), self.token.encode())
            except (TypeError, ValueError, AttributeError, asyncio.TimeoutError):
                ok = False
            if not ok:
                await ws.close(code=4001)
                return ws
            await ws.send_str(json.dumps({"tipo": "estado", "estado": self.foto()}, ensure_ascii=False))
            self.pantallas.add(ws)
            try:
                async for _ in ws:
                    pass
            finally:
                self.pantallas.discard(ws)
            return ws

        app.router.add_get("/", pagina)
        app.router.add_get("/eventos", eventos)
        app.router.add_get(r"/icono/{id:\d+}", icono)
        app.router.add_get("/api/estado", estado)
        app.router.add_get("/api/catalogo", catalogo)
        app.router.add_get("/api/mensajes", mensajes)

        async def vida(_):
            fondo = [asyncio.create_task(self.actualizar()),
                     asyncio.create_task(self.lcu.mantener(self.al_conectar, self.al_evento, self.al_cerrar))]
            yield
            for t in fondo:
                t.cancel()
            await asyncio.gather(*fondo, return_exceptions=True)

        app.cleanup_ctx.append(vida)
        return app


def mi_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


async def principal():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=8777)
    ap.add_argument("--demo", action="store_true", help="partida simulada, sin League")
    ap.add_argument("--host", default="0.0.0.0", help="127.0.0.1 para no aceptar el celular")
    ap.add_argument("--datos", type=Path, help="carpeta de datos")
    ap.add_argument("--lockfile", help="ruta del lockfile si League está en otra carpeta")
    a = ap.parse_args()
    datos, lock = a.datos or RAIZ / "datos", a.lockfile
    if a.demo:
        import simulador
        datos = a.datos or RAIZ / "datos-demo"
        datos.mkdir(exist_ok=True)
        lock = await simulador.arrancar(datos)
    p = Puente(datos, lock)
    corredor = web.AppRunner(p.app(), access_log=None)
    await corredor.setup()
    await web.TCPSite(corredor, a.host, a.puerto).start()
    url = f"http://{mi_ip()}:{a.puerto}/#t={p.token}"
    print(f"\nAbre esto en tu celular (mismo Wi-Fi):\n\n  {url}\n")
    try:
        import qrcode
        q = qrcode.QRCode(border=1)
        q.add_data(url)
        b = io.StringIO()
        q.print_ascii(out=b, invert=True)
        print(b.getvalue())
    except (ImportError, UnicodeEncodeError):
        pass
    print("Esa dirección lleva tu clave: no la compartas.")
    print("Partida simulada lista." if a.demo else "Buscando el cliente de League...")
    try:
        await asyncio.Event().wait()
    finally:
        await corredor.cleanup()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        asyncio.run(principal())
    except KeyboardInterrupt:
        pass
