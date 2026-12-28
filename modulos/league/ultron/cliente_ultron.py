"""Conecta a Ultron con el puente. Necesita: pip install aiohttp

    lol = PuenteLoL(token="...")          # el de datos/token.txt
    await lol.accion("confirmar", tipo="ban", campeon="Zed")
    async for estado in lol.escuchar(): ...
"""
import asyncio
import json
from pathlib import Path

import aiohttp

# Definiciones para function calling (JSON Schema)
HERRAMIENTAS = json.loads(Path(__file__).with_name("herramientas.json").read_text("utf-8"))
RUTAS = {
    "lol_responder_partida": "aceptar", "lol_marcar_campeon": "marcar", "lol_confirmar_campeon": "confirmar",
    "lol_crear_sala": "sala", "lol_buscar_partida": "buscar", "lol_proponer_respuesta": "borrador",
}


class PuenteLoL:
    def __init__(self, token, base="http://127.0.0.1:8777"):
        self.base, self.token = base, token
        self.cab = {"Authorization": f"Bearer {token}"}

    async def _pedir(self, metodo, ruta, **kw):
        async with aiohttp.ClientSession(headers=self.cab) as s:
            async with s.request(metodo, f"{self.base}/api/{ruta}", **kw) as r:
                d = await r.json()
                if r.status >= 400:
                    raise RuntimeError(d["error"])
                return d

    async def estado(self):
        return await self._pedir("GET", "estado")

    async def catalogo(self):
        return await self._pedir("GET", "catalogo")

    async def mensajes(self, chat_id):
        return await self._pedir("GET", "mensajes", params={"id": chat_id})

    async def accion(self, nombre, **datos):
        return await self._pedir("POST", nombre, json=datos)

    async def ejecutar(self, herramienta, argumentos):
        """Ejecuta una llamada de herramienta hecha por el modelo de Ultron."""
        if herramienta == "lol_ver_estado":
            return await self.estado()
        if herramienta == "lol_leer_chat":
            return await self.mensajes(argumentos["id"])
        return await self.accion(RUTAS[herramienta], **argumentos)

    async def escuchar(self):
        """Entrega el estado completo cada vez que algo cambia; se reconecta solo."""
        while True:
            try:
                async with aiohttp.ClientSession() as s, s.ws_connect(self.base + "/eventos") as ws:
                    await ws.send_json({"token": self.token})
                    async for m in ws:
                        if m.type == aiohttp.WSMsgType.TEXT:
                            yield json.loads(m.data)["estado"]
                    if ws.close_code == 4001:
                        raise PermissionError("Token incorrecto")
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(3)
