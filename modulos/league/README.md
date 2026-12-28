# Puente LoL

Controla el cliente de League of Legends desde el celular o desde Ultron.

    League (tu PC) <-> puente.py <-> celular (web)
                                 <-> Ultron (HTTP / WebSocket)

## Empezar (Windows)

1. Instala Python 3.10 o superior.
2. Prueba sin League: abre una terminal en esta carpeta y ejecuta `iniciar.bat --demo`.
3. Para usarlo de verdad, abre League y haz doble clic en `iniciar.bat`.
4. Escanea el QR con el celular, en el mismo Wi-Fi. Si Windows pregunta, permite solo redes privadas.
5. En "Campeones", agrega los que juegas y los que baneas por rol.

Si League está en otra carpeta: `iniciar.bat --lockfile "E:\Juegos\League of Legends\lockfile"`.

## Conectar a Ultron

`ultron/cliente_ultron.py` es un cliente listo y `ultron/herramientas.json` trae las definiciones para
function calling (formato `input_schema`; en OpenAI renombra esa clave a `parameters`).
El token está en `datos/token.txt`.

```python
lol = PuenteLoL(token=open("datos/token.txt").read().strip())
await lol.accion("confirmar", tipo="ban", campeon="Zed")
async for estado in lol.escuchar():
    if estado["aceptar"]: ...   # que Ultron te avise por voz
```

En otro lenguaje, usa HTTP con `Authorization: Bearer TOKEN`:

| Ruta | Cuerpo |
|---|---|
| GET /api/estado | |
| GET /api/catalogo | |
| GET /api/mensajes?id=CHAT | |
| POST /api/sala | `{"cola": 420}` |
| POST /api/salir | `{}` |
| POST /api/roles | `{"roles": ["MIDDLE", "UTILITY"]}` |
| POST /api/buscar | `{"buscar": true}` |
| POST /api/invitacion | `{"id": "...", "aceptar": true}` |
| POST /api/aceptar | `{"aceptar": true}` |
| POST /api/marcar | `{"campeon": "Ahri"}` |
| POST /api/confirmar | `{"tipo": "pick", "campeon": "Ahri"}` |
| POST /api/banca | `{"campeon": "Lux"}` |
| POST /api/mensaje | `{"id": "...", "texto": "..."}` |
| POST /api/borrador | `{"id": "...", "texto": "..."}` |
| POST /api/descartar | `{"id": "..."}` |
| POST /api/ajustes | `{"pool": {"middle": [103]}}` |

WebSocket `/eventos`: el primer mensaje debe ser `{"token": "..."}`; luego llega el estado en cada cambio.

## Reglas de Riot

- La API del cliente (LCU) no tiene soporte oficial y puede cambiar con un parche.
- Los términos de Riot prohíben los programas de automatización. Por eso cada aceptar, pick y ban responde
  a una orden tuya: un toque o una frase a Ultron. No conectes estas acciones a un temporizador ni a un evento.
- Si vas a compartir la app, regístrala antes en developer.riotgames.com.
- No hay control dentro de la partida.

## Seguridad

- La dirección del QR contiene tu clave. Para cambiarla, borra `datos/token.txt` y reinicia.
- No abras el puerto 8777 en el router. Fuera de casa, usa una VPN como Tailscale.
- Los avisos pasan por ntfy.sh y solo dicen "Partida encontrada" o "Es tu turno".
