"""Cliente de League falso para probar sin abrir el juego (puente.py --demo)."""
import asyncio
import json
import random
import time
from datetime import datetime, timezone

from aiohttp import web

NOMBRES = {
    266: ("Aatrox", "fighter", "Physical"), 103: ("Ahri", "mage", "Magic"), 84: ("Akali", "assassin", "Magic"),
    12: ("Alistar", "tank", "Magic"), 32: ("Amumu", "tank", "Magic"), 22: ("Ashe", "marksman", "Physical"),
    53: ("Blitzcrank", "tank", "Magic"), 51: ("Caitlyn", "marksman", "Physical"), 122: ("Darius", "fighter", "Physical"),
    131: ("Diana", "fighter", "Magic"), 81: ("Ezreal", "marksman", "Physical"), 86: ("Garen", "fighter", "Physical"),
    222: ("Jinx", "marksman", "Physical"), 145: ("Kai'Sa", "marksman", "Physical"), 55: ("Katarina", "assassin", "Magic"),
    64: ("Lee Sin", "fighter", "Physical"), 89: ("Leona", "tank", "Magic"), 127: ("Lissandra", "mage", "Magic"),
    99: ("Lux", "mage", "Magic"), 54: ("Malphite", "tank", "Magic"), 111: ("Nautilus", "tank", "Magic"),
    61: ("Orianna", "mage", "Magic"), 134: ("Syndra", "mage", "Magic"), 412: ("Thresh", "support", "Magic"),
    112: ("Viktor", "mage", "Magic"), 157: ("Yasuo", "fighter", "Physical"), 777: ("Yone", "assassin", "Physical"),
    238: ("Zed", "assassin", "Physical"),
}
ROLES = ["top", "jungle", "middle", "bottom", "utility"]
YO = {"gameName": "Invocador", "summonerId": 1, "puuid": "yo", "summonerLevel": 214}


class Sim:
    def __init__(self):
        self.fase, self.sala, self.ready, self.sel = "None", None, None, None
        self.oyentes, self.tarea = set(), None
        self.roles = ["MIDDLE", "UTILITY"]
        self.chats = {
            "a1@pvp.net": {"nombre": "Mateo", "msgs": [(2, "jugamos una en la noche?"), (1, "dale, a las 9"), (2, "trae a Ahri porfa")]},
            "b2@pvp.net": {"nombre": "Lucía", "msgs": [(3, "buena partida!!")]},
        }

    async def emitir(self, *uris):
        for u in uris:
            for ws in list(self.oyentes):
                await ws.send_str(json.dumps([8, "OnJsonApiEvent", {"uri": u, "eventType": "Update", "data": None}]))

    async def poner(self, fase):
        self.fase = fase
        await self.emitir("/lol-gameflow/v1/gameflow-phase", "/lol-lobby/v2/lobby",
                          "/lol-matchmaking/v1/ready-check", "/lol-champ-select/v1/session")

    def iniciar(self, c):
        if self.tarea and self.tarea is not asyncio.current_task():
            self.tarea.cancel()
        self.tarea = asyncio.create_task(c)

    async def cola(self):
        await self.poner("Matchmaking")
        await asyncio.sleep(4)
        self.ready = {"state": "InProgress", "playerResponse": "None", "timer": 0}
        await self.poner("ReadyCheck")
        for i in range(12):
            await asyncio.sleep(1)
            self.ready["timer"] = i + 1
            await self.emitir("/lol-matchmaking/v1/ready-check")
            if self.ready["playerResponse"] == "Accepted" and i >= 1:
                self.ready = None
                return await self.seleccion()
            if self.ready["playerResponse"] == "Declined":
                break
        self.ready = None
        await self.poner("Lobby")

    def reloj(self, fase, s):
        self.sel["timer"] = {"phase": fase, "adjustedTimeLeftInPhase": s * 1000, "internalNowInEpochMs": int(time.time() * 1000)}

    async def seleccion(self):
        ac = [{"id": i + 1, "actorCellId": i, "type": "ban", "championId": 0, "completed": False, "isInProgress": False,
               "isAllyAction": i < 5} for i in range(10)]
        orden = [0, 5, 6, 1, 3, 7, 8, 2, 4, 9]
        pk = [{"id": 11 + k, "actorCellId": c, "type": "pick", "championId": 0, "completed": False, "isInProgress": False,
               "isAllyAction": c < 5} for k, c in enumerate(orden)]
        eq = lambda d: [{"cellId": d + i, "championId": 0, "championPickIntent": 0,
                         "assignedPosition": ROLES[i] if d == 0 else "", "summonerId": 0} for i in range(5)]
        self.sel = {"localPlayerCellId": 2, "myTeam": eq(0), "theirTeam": eq(5), "actions": [ac] + [[p] for p in pk],
                    "benchEnabled": False, "benchChampions": []}
        for i, c in ((0, 86), (1, 64), (3, 222)):
            self.sel["myTeam"][i]["championPickIntent"] = c
        self.reloj("PLANNING", 8)
        await self.poner("ChampSelect")
        await asyncio.sleep(8)
        for a in ac:
            a["isInProgress"] = True
        self.reloj("BAN_PICK", 27)
        await self.emitir("/lol-champ-select/v1/session")
        otros = [157, 238, 55, 84, 122, 53, 145, 777, 131]
        fin = time.time() + 27
        for a, c in zip([a for a in ac if a["actorCellId"] != 2], otros):
            await asyncio.sleep(0.7)
            a.update(championId=c if c not in self.usados() else 0, completed=True, isInProgress=False)
            await self.emitir("/lol-champ-select/v1/session")
        while not ac[2]["completed"] and time.time() < fin:
            await asyncio.sleep(0.2)
        ac[2].update(completed=True, isInProgress=False)
        plan = {0: [86, 266], 5: [54, 266], 6: [32, 64], 1: [64, 32], 3: [222, 22], 7: [134, 112], 8: [51, 81], 4: [412, 89], 9: [111, 12]}
        for p in pk:
            p["isInProgress"] = True
            t = 27 if p["actorCellId"] == 2 else 2
            self.reloj("BAN_PICK", 27)
            await self.emitir("/lol-champ-select/v1/session")
            fin = time.time() + t
            while time.time() < fin and not p["completed"]:
                await asyncio.sleep(0.2)
            if p["actorCellId"] == 2 and not p["completed"]:  # se acabo el tiempo
                self.sel = None
                return await self.poner("Lobby")
            if p["actorCellId"] != 2:
                p["championId"] = next(c for c in plan[p["actorCellId"]] + list(NOMBRES) if c not in self.usados())
            p.update(completed=True, isInProgress=False)
            self.jugador(p["actorCellId"])["championId"] = p["championId"]
        self.reloj("FINALIZATION", 10)
        await self.emitir("/lol-champ-select/v1/session")
        await asyncio.sleep(10)
        self.sel = None
        await self.poner("InProgress")
        await asyncio.sleep(12)
        await self.poner("EndOfGame")
        await asyncio.sleep(4)
        await self.poner("Lobby")

    def jugador(self, celda):
        return (self.sel["myTeam"] + self.sel["theirTeam"])[celda]

    def usados(self):
        return {a["championId"] for g in self.sel["actions"] for a in g if a["completed"]}

    def historial(self):
        r = random.Random(7)
        return {i: {"gameId": i, "queueId": 420, "gameDuration": 1800,
                    "participantIdentities": [{"participantId": 1, "player": {"puuid": "yo"}}],
                    "participants": [{"participantId": k + 1, "teamId": 100 if k < 5 else 200, "championId": c,
                                      "stats": {"win": r.random() < (.62 if c0 == 103 else .48)}}
                                     for k, c in enumerate([c0] + r.sample(sorted(set(NOMBRES) - {c0}), 9))]}
                for i in range(1, 36) for c0 in [r.choice([103, 103, 61, 134, 99])]}

    async def api(self, req):
        r, m = req.path, req.method
        ok = lambda d=None: web.json_response(d) if d is not None else web.Response(status=204)
        no = lambda s=404, t="No disponible": web.json_response({"message": t}, status=s)
        d = await req.json() if req.can_read_body else {}
        if r == "/":
            ws = web.WebSocketResponse()
            await ws.prepare(req)
            self.oyentes.add(ws)
            async for _ in ws:
                pass
            self.oyentes.discard(ws)
            return ws
        if r.endswith("current-summoner"):
            return ok(YO)
        if r.endswith("champion-summary.json"):
            return ok([{"id": k, "name": v[0], "roles": [v[1]]} for k, v in NOMBRES.items()])
        if "/assets/v1/champions/" in r:
            return ok({"tacticalInfo": {"damageType": "k" + NOMBRES[int(r.split("/")[-1][:-5])][2]}})
        if r.endswith("champion-mastery"):
            return ok([{"championId": 103, "championPoints": 210000}, {"championId": 61, "championPoints": 90000},
                       {"championId": 134, "championPoints": 60000}, {"championId": 99, "championPoints": 45000}])
        if r.endswith("current-summoner/matches"):
            return ok({"games": {"games": list(self.historial().values())}})
        if "/lol-match-history/v1/games/" in r:
            return ok(self.historial()[int(r.split("/")[-1])])
        if r.endswith("gameflow-phase"):
            return ok(self.fase)
        if r.endswith("received-invitations"):
            return ok([])
        if r.endswith("matchmaking/search"):
            if m == "POST":
                self.iniciar(self.cola())
            else:
                self.tarea and self.tarea.cancel()
                await self.poner("Lobby")
            return ok()
        if r.endswith("position-preferences"):
            self.roles = [d["firstPreference"], d["secondPreference"]]
            await self.emitir("/lol-lobby/v2/lobby")
            return ok()
        if r.endswith("/v2/lobby"):
            if m == "POST":
                self.sala = d["queueId"]
                await self.poner("Lobby")
            elif m == "DELETE":
                self.sala = None
                await self.poner("None")
            if not self.sala:
                return no() if m == "GET" else ok()
            return ok({"gameConfig": {"queueId": self.sala}, "members": [1], "canStartActivity": True,
                       "localMember": {"isLeader": True, "firstPositionPreference": self.roles[0], "secondPositionPreference": self.roles[1]}})
        if "ready-check" in r:
            if not self.ready:
                return no()
            if m == "POST":
                self.ready["playerResponse"] = "Accepted" if r.endswith("accept") else "Declined"
                await self.emitir("/lol-matchmaking/v1/ready-check")
                return ok()
            return ok(self.ready)
        if "champ-select" in r:
            if not self.sel:
                return no()
            if r.endswith("-ids"):
                return ok([c for c in NOMBRES if c not in self.usados()])
            if "/actions/" in r:
                a = next(a for g in self.sel["actions"] for a in g if a["id"] == int(r.split("/")[-1]))
                if a["completed"] or d["championId"] in self.usados():
                    return no(500, "Acción no válida")
                a["championId"] = d["championId"]
                if a["type"] == "pick":
                    self.jugador(2)["championPickIntent"] = d["championId"]
                if d.get("completed"):
                    a.update(completed=True, isInProgress=False)
                await self.emitir("/lol-champ-select/v1/session")
                return ok()
            return ok(self.sel)
        if r.endswith("/conversations"):
            return ok([{"id": k, "type": "chat", "gameName": v["nombre"], "unreadMessageCount": int(v["msgs"][-1][0] != 1),
                        "lastMessage": {"body": v["msgs"][-1][1], "timestamp": f"2026-01-0{9 - i}", "type": "chat"}}
                       for i, (k, v) in enumerate(self.chats.items())])
        if r.endswith("/messages"):
            c = self.chats[req.path.split("/")[-2]]
            if m == "POST":
                c["msgs"].append((1, d["body"]))
                await self.emitir("/lol-chat/v1/conversations")
                return ok({})
            return ok([{"fromSummonerId": q, "body": t, "type": "groupchat",
                        "timestamp": datetime.now(timezone.utc).isoformat()} for q, t in c["msgs"]])
        return no()


async def arrancar(carpeta):
    app = web.Application()
    app.router.add_route("*", "/{t:.*}", Sim().api)
    c = web.AppRunner(app, access_log=None)
    await c.setup()
    s = web.TCPSite(c, "127.0.0.1", 0)
    await s.start()
    f = carpeta / "lockfile"
    f.write_text(f"LeagueClient:0:{c.addresses[0][1]}:demo:http")
    arrancar.vivo = c
    return str(f)
