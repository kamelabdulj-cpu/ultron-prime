# ULTRON PRIME

Asistente personal para Windows, en español. Le hablas o le escribes y maneja tu PC: abre programas, controla la música, edita fotos, ayuda en League of Legends y se deja controlar desde el celular. La voz, la IA y la edición de fotos pueden funcionar dentro de tu PC, sin internet.

## Instalar

1. Pulsa **Code > Download ZIP** en esta página y descomprime la carpeta.
2. Abre **`INSTALAR.bat`**. Baja unos 190 MB, lo prepara todo y abre ULTRON. No necesitas administrador, Python ni Node.
3. En ULTRON, entra en **Modelos** y pulsa **Instalar todo lo recomendado**.

Si Windows avisa de un editor desconocido, es porque el programa no lleva una firma de pago: *Más información > Ejecutar de todas formas*.

## Modelos

ULTRON descarga cada archivo de su página oficial, comprueba que llegó bien y lo coloca en su sitio. Si se corta la conexión o lo pausas, sigue donde quedó. Antes de empezar mira si cabe en tu disco, y puedes elegir otro.

| Paquete | Para qué | Descarga | Tu PC |
|---|---|---|---|
| Voz | Entender lo que dices | 148 MB | Cualquiera |
| Image Studio | Editar fotos | 10,8 GB | Gráfica NVIDIA de 4 GB; mejor 6 o más |
| IA de este PC | Conversar y entender imágenes sin internet | 29,4 GB | 24 GB de RAM |
| IA sin restricciones (opcional) | Variante que casi nunca se niega a responder | 29,4 GB, o 16,2 si ya tienes la anterior | 24 GB de RAM |

**¿Tu PC no llega?** Usa el modo gratuito en línea: en Ajustes, pega una clave gratuita de [Groq](https://console.groq.com) o [Gemini](https://aistudio.google.com).

Se ha usado en un PC con Windows 11, 24 GB de RAM y una RTX 4060 de 8 GB. En otros equipos puede ir distinto.

## Qué hace

- **Conversación y voz:** órdenes habladas o escritas, memoria, recordatorios y automatizaciones.
- **Control del PC:** programas, volumen, carpetas y YouTube Music.
- **Image Studio:** pides el cambio con palabras o pintas la zona a mano. Tiene límites: no hace contenido sexual ni altera de forma realista a personas reales.
- **League of Legends:** recomendaciones y estado de la partida. No simula teclas ni lee la memoria del juego, y nunca acepta ni elige por ti.
- **WhatsApp encima del juego:** con respuestas sugeridas. Nada se envía sin tu clic.
- **Celular:** control desde el navegador en tu Wi-Fi, y un widget para iPhone.
- **TV Box:** mando y panel CyberHUD en la tele.
- **Developer Mode:** analiza y corrige proyectos de código en un entorno aislado.

El botón **Parada** bloquea todas las acciones al instante.

## Tus datos

Se guardan en `%LOCALAPPDATA%\ULTRON\datos`. Las claves se cifran con tu cuenta de Windows; la memoria no está cifrada. En los modos en línea, tus mensajes van al proveedor que elijas.

Para actualizar, descarga la versión nueva y abre su `INSTALAR.bat`. Para quitarlo, `DESINSTALAR.bat`: borra el programa y conserva tus datos y modelos.

## Para programadores

Arquitectura y cómo ampliar: [docs/CONTINUIDAD.md](docs/CONTINUIDAD.md). Pruebas sin internet: `python pruebas/test_tron.py` y las demás de `pruebas/`.

## Licencias de terceros

Los modelos y programas ajenos no están en este repositorio: se bajan de sus autores al instalar y cada uno tiene su licencia. [Fooocus](https://github.com/lllyasviel/Fooocus) (GPL-3.0), [llama.cpp](https://github.com/ggml-org/llama.cpp) y [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT), [Qwen4](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (Apache 2.0), [Segment Anything](https://github.com/facebookresearch/segment-anything) (Apache 2.0), [Electron](https://github.com/electron/electron) (MIT) y [Juggernaut XL v8](https://huggingface.co/RunDiffusion/Juggernaut-XL-v8) (CreativeML Open RAIL-M, que prohíbe ciertos usos). La letra Saira usa la [Open Font License](interfaz/SAIRA_LICENCIA.txt).

Proyecto personal, sin relación con Marvel, Riot Games, WhatsApp, Google ni los autores anteriores.
