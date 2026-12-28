# Continuar el proyecto

Para quien retome ULTRON.

## Reglas del proyecto
- ULTRON (`tron.py` + `ultron/`) es el único cerebro. League Bridge, WhatsApp Overlay y CyberHUD son módulos en `modulos/`; no dupliques memoria, IA ni avisos.
- No declares terminado lo que no se haya probado en Windows. No inventes resultados ni muestres estados falsos.
- Riot: aceptar, elegir y banear solo por orden del usuario en el momento (`solo_usuario`). Nunca desde un temporizador, evento o agente.
- Vanguard: nada de teclas simuladas, hooks, inyección ni lectura de memoria del juego. WhatsApp: nada de envío automático.
- Todo lo que ejecuta acciones pasa por `cerebro.ejecutar`: ahí están permisos, confirmación, parada y registro.
- El núcleo usa solo la biblioteca estándar, más aiohttp, psutil y qrcode para los módulos.
- Descargas (`ultron/modelos.py`, `escritorio/piezas.json`): solo de páginas oficiales, con tamaño y huella. No subas al repositorio modelos, claves ni datos de `datos/`.

## Órdenes útiles
- Pruebas, sin internet: `python pruebas/test_tron.py`, `test_dev.py`, `test_auto.py`, `test_movil.py`, `test_estudio.py`, `test_modelos.py` y `node pruebas/test_red.js`.
- Datos de la app instalada: `%LOCALAPPDATA%\ULTRON\datos` (`nucleo.log`, `fooocus.log`, `ia_local.log`).
- Probar un cambio: abre `INSTALAR.bat`, o copia el archivo a `%LOCALAPPDATA%\Programs\ULTRON PRIME\resources\nucleo` y usa Reiniciar núcleo.
- Construir un instalador .exe: `docs/CONSTRUIR.md`.

## Cómo encaja todo

Una orden llega por la interfaz, la voz o un módulo a `tron.py`, que la pasa a `cerebro.atender`. Si una frase conocida basta, se hace sin IA. Si no, `cerebro.razonar` consulta un modelo, que pide herramientas. Todas pasan por `cerebro.ejecutar`: permisos, confirmación, parada y registro.

| Archivo de `ultron/` | Función |
|---|---|
| `cerebro.py` | Frases, razonamiento, ejecución, autorización y revisión |
| `herramientas.py` | Catálogo de acciones (`tool(...)`) |
| `proveedores.py`, `local.py` | Modelos, elección, cuotas y adaptadores; IA de este PC |
| `memoria.py`, `bus.py`, `avisos.py` | SQLite, eventos y avisos |
| `agentes.py`, `objetivos.py`, `noche.py` | Tareas, planes con dependencias y turno de noche |
| `dev.py`, `aislado.py` | Developer Mode y aislamiento de programas |
| `mejora.py` | Cambios del propio código con prueba, respaldo y vuelta atrás |
| `autoconocimiento.py` | Qué modelos, capacidades y estados hay de verdad |
| `modelos.py` | Sección Modelos: descarga, comprueba e instala la voz, Image Studio y la IA local |
| `modulos.py` y `modulos/` | League Bridge, WhatsApp Overlay y CyberHUD |
| `tv.py`, `hud.py`, `voz.py`, `orden.py`, `tresd.py` | TV Box, HUD, voz, carpetas y 3D |

La interfaz está en `interfaz/`: `app.js` (base y secciones clásicas), `mando.js`, `dev.js`, `auto.js`, `estudio.js` y `modelos.js`. Cada archivo registra sus secciones en `window.SECCIONES`.

## Iniciar y probar

- Núcleo sin ventana: `python tron.py --sin-ventana`. Con `TRON_PORT` y `TRON_DATOS` se levanta otro sin tocar los datos reales; `ULTRON_IA_LOCAL` indica la carpeta de la IA local.
- Pruebas: `python pruebas/test_tron.py`, `test_dev.py`, `test_auto.py`, `test_movil.py`, `test_estudio.py`, `test_modelos.py` y `node pruebas/test_red.js`. No usan internet. Ejecuta PowerShell, Git y el aislamiento reales solo `test_dev.py`.
- Dependencias: Python 3.13, aiohttp, psutil y qrcode. Developer Mode usa el Git, Node o Python que ya tenga el PC.

## Ampliar

- **Una herramienta:** añade `tool(nombre, descripción, función, parámetros)` en `herramientas.py`. `lectura=True` si no cambia nada; `confirmar=` si debe preguntar; `usuario=True` si un agente no puede usarla; `autorizable=True` si la tarea debe esperar el sí del usuario.
- **Un agente:** desde Centro de Mando > Administrar agentes. Los de fábrica están en `agentes.AGENTES`.
- **Un proveedor de IA:** desde Centro de Mando > Proveedores de IA, si es compatible con OpenAI. Si no, un adaptador en `proveedores.ADAPTADOR` y su ficha en `INFO`.
- **Un modelo descargable:** su ficha en `modelos.PIEZAS` (enlace oficial, tamaño exacto y SHA-256) y el paquete que lo usa en `modelos.PAQUETES`.
- **Un módulo:** una carpeta en `modulos/` con su manifiesto; copia la estructura de `modulos/cyberhud`.
- **Una pantalla:** `window.SECCIONES = {...window.SECCIONES, id: ['Título', async (P) => {...}, ancha]}`.

## Herramientas según el modelo

| Modo | Modelos | Cómo funciona |
|---|---|---|
| Nativas | Qwen4 normal, Groq, Gemini, Claude y los de Ollama que las admiten | Formato propio del proveedor |
| Por texto | Los que las rechazan | ULTRON las describe y lee un bloque `<herramienta>`; un formato mal escrito se devuelve como error, no se adivina |
| Ninguna | Qwen4 «sin restricciones» | Solo conversa, por decisión de seguridad |

Un modelo pequeño usará peor las herramientas aunque las admita.

## Developer Mode

Di «activa el modo desarrollador» o abre su pantalla, elige la carpeta de un proyecto y da permisos. Ejemplos: «analiza este proyecto y encuentra errores», «ejecuta las pruebas y corrige los fallos», «revisa los cambios antes de guardarlos».

- **Permisos por proyecto:** lectura, edición, ejecución, instalación y Git. Solo los cambia el usuario en la pantalla. Lo demás (borrar, comandos desconocidos, paquetes nuevos, ejecutar sin aislar) detiene la tarea hasta que lo autorices. El turbo no lo salta.
- **Aislamiento:** los programas no pueden escribir fuera del proyecto ni leer los datos de ULTRON. Tienen límites de memoria, procesos y tiempo, y mueren al cerrar ULTRON.
- **Vuelta atrás:** antes del primer cambio se copia el código a `datos/dev/<n>/partida`.

Limitaciones conocidas:
- Un programa aislado puede leer otros archivos del usuario y usar internet. No abras proyectos en los que no confíes con el permiso de ejecución.
- Un script del propio proyecto, como `npm run publicar`, se ejecuta sin preguntar y podría enviar cosas fuera.
- El análisis estático propio cubre Python y JSON. Para otros lenguajes se usan las herramientas del proyecto.
- Trabaja un agente cada vez, porque la IA local solo atiende una petición.
- No abre el ULTRON que está en marcha: para cambiarlo usa Mejoras, o abre una copia.
- Git no usa worktrees ni sube cambios a internet.

## Image Studio

- `ultron/estudio.py`: proyectos y versiones (`DATA/estudio/<id>/`), plan de la IA, edición manual, intercambio de modelos y registro. Todo entra por `cerebro.ejecutar` (`imagen_editar`, `imagen_manual`, `imagen_modelo`, `imagen_version`...).
- `ultron/fooocus_puente.py`: adaptador. Fooocus no tiene API; se ejecuta con **su** Python, recibe `trabajo.json`, usa su `async_worker` por dentro y contesta líneas `@@{json}`. No modifica nada de Fooocus y bloquea cualquier descarga.
- **Con palabras:** Qwen4 mira la imagen y propone un plan (JSON validado) → se apaga → Fooocus edita → se cierra y devuelve la memoria. `local.E["prestada"]` impide que la IA vuelva a encenderse a mitad.
- **Manual:** el usuario pinta la zona (`pintada_*.png`); no hay IA salvo para traducir el texto.
- Fuera de la máscara se copian los píxeles originales y se comprueba (`intacto`).
- **Dónde está Fooocus:** `config.estudio.fooocus`; si no, `Fooocus/Fooocus` dentro de la carpeta elegida en Modelos (`~/ULTRON`). Solo sirven los modelos SDXL.
- No uses stdin para vigilar al proceso padre: en Windows bloquea la carga de bibliotecas.
- Recorte: SAM si existe `models/sam/sam_vit_b_01ec64.pth`; si no, GrabCut.
- Pruebas: `python pruebas/test_estudio.py` (imita Fooocus y la IA; lo real se prueba a mano).

## Widget del iPhone

`interfaz/widget-iphone.js` es un script para la aplicación Scriptable. Se copia desde Control en el celular; guarda una llave propia que solo sirve para leer `/api/widget`, nunca para dar órdenes.

## Volver atrás

1. App instalada: `INSTALAR.bat` conserva la versión previa en `ULTRON PRIME.anterior-<fecha>`, junto a la nueva.
2. Una mejora automática: Mejoras > Deshacer. Si impide arrancar, ULTRON repone el archivo solo al tercer intento.
