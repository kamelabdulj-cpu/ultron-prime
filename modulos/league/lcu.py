"""Conexion con el cliente de League (LCU): API local en 127.0.0.1."""
import asyncio
import json
import os
from pathlib import Path

import aiohttp
import psutil
from yarl import URL

RUTAS = [
    r"C:\Riot Games\League of Legends\lockfile",
    r"D:\Riot Games\League of Legends\lockfile",
    "/Applications/League of Legends.app/Contents/LoL/lockfile",
]
PROCESOS = {"LeagueClientUx.exe", "LeagueClient.exe", "LeagueClientUx", "LeagueClient"}


class ErrorLCU(Exception):
    def __init__(self, estado, mensaje):
        super().__init__(mensaje)
        self.estado = estado


def buscar_lockfile(extra=None):
    """Devuelve (puerto, clave, protocolo) o None si el cliente esta cerrado."""
    candidatas = [extra] if extra else []
    candidatas += RUTAS
    for p in psutil.process_iter():  # la ruta solo se pide a League, y un proceso ilegible no detiene la búsqueda
        try:
            if p.name() in PROCESOS:
                candidatas.append(os.path.join(os.path.dirname(p.exe()), "lockfile"))
        except (OSError, psutil.Error):
            continue
    for ruta in candidatas:
        try:
            _, _, puerto, clave, proto = Path(ruta).read_text().strip().split(":")
            return int(puerto), clave, proto
        except (OSError, ValueError):
            continue
    return None


class LCU:
    def __init__(self, lockfile=None):
        self.lockfile = lockfile
        self.sesion = None
        self.base = None

    @property
    def conectado(self):
        return self.sesion is not None

    async def pedir(self, metodo, ruta, cuerpo=None, crudo=False):
        if not self.sesion:
            raise ErrorLCU(503, "El cliente de League no está abierto")
        try:
            async with self.sesion.request(metodo, URL(self.base + ruta, encoded=True), json=cuerpo) as r:
                datos = await r.read()
                if r.status >= 400:
                    try:
                        msg = json.loads(datos).get("message", "")
                    except (ValueError, AttributeError):
                        msg = ""
                    raise ErrorLCU(r.status, msg or f"League respondió {r.status}")
                if crudo:
                    return datos
                return json.loads(datos) if datos else None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise ErrorLCU(503, "Se perdió la conexión con el cliente de League") from e

    async def get(self, ruta, defecto=None):
        """GET que devuelve `defecto` cuando el recurso no existe en esta fase."""
        try:
            return await self.pedir("GET", ruta)
        except ErrorLCU:
            return defecto

    async def mantener(self, al_conectar, al_evento, al_cerrar):
        """Bucle infinito: conecta, escucha eventos y reconecta."""
        while True:
            cred = await asyncio.to_thread(buscar_lockfile, self.lockfile)
            if cred:
                puerto, clave, proto = cred
                self.base = f"{proto}://127.0.0.1:{puerto}"
                # El certificado de League es autofirmado; solo hablamos con 127.0.0.1.
                s = aiohttp.ClientSession(
                    auth=aiohttp.BasicAuth("riot", clave),
                    connector=aiohttp.TCPConnector(ssl=False),
                    timeout=aiohttp.ClientTimeout(total=8),
                )
                try:
                    url = self.base.replace("http", "ws", 1) + "/"
                    async with s.ws_connect(url, max_msg_size=0, heartbeat=None) as ws:
                        await ws.send_str(json.dumps([5, "OnJsonApiEvent"]))
                        self.sesion = s
                        await al_conectar()
                        async for m in ws:
                            if m.type == aiohttp.WSMsgType.TEXT and m.data:
                                t = json.loads(m.data)
                                if len(t) == 3 and t[0] == 8:
                                    al_evento(t[2]["uri"], t[2].get("data"))
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ErrorLCU):
                    pass
                finally:
                    estaba = self.sesion is not None
                    self.sesion = None
                    await s.close()
                    if estaba:
                        await al_cerrar()
            await asyncio.sleep(3)
