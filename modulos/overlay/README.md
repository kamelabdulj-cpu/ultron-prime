# Ultron Overlay

Ventana con WhatsApp encima del juego. Se abre con una tecla, escribes, Enter envía y vuelves a la partida.

## Instalar (Windows 10/11)

1. Instala Node.js LTS desde https://nodejs.org
2. Descomprime esta carpeta en un sitio fijo y abre `INSTALAR.bat`. Durante la prueba verás ventanas unos segundos: no toques nada.
3. Abre `INICIAR.bat`. Aparece un círculo rojo junto al reloj.
4. Pulsa F8 y escanea el QR desde el teléfono (WhatsApp > Dispositivos vinculados). Solo la primera vez. Si el QR no cabe, agranda con Alt+Re Pág y Alt+Inicio.
5. En LoL: Opciones > Video > Modo de ventana > **Sin bordes**. En pantalla completa exclusiva no se ve ninguna ventana encima.

## Teclas

| Tecla | Qué hace |
|---|---|
| F8 | Abre con el cursor listo para escribir. Otra vez F8: vuelve al juego |
| Enter | Envía y vuelve al juego. Con la caja vacía, solo cierra |
| Esc | Vuelve al juego sin enviar (el borrador se conserva) |
| F9 | Deja el chat fijo a la vista, o lo oculta. Los clics lo atraviesan y llegan al juego |
| F10 | Siguiente panel (WhatsApp, Discord, Telegram) |

Con la ventana abierta para escribir (borde rojo):

| Tecla | Qué hace |
|---|---|
| Ctrl+B | Lista de chats / conversación |
| Alt+flechas | Mover |
| Alt+Re Pág / Av Pág | Más alta / más baja |
| Alt+Inicio / Fin | Más ancha / más angosta |
| Ctrl + / Ctrl - | Tamaño del texto |

Mientras escribes, el teclado no controla a tu campeón, igual que con el chat de LoL. Si LoL usa F8, F9 o F10, cambia las teclas de un lado o del otro.

## Configuración

Círculo rojo > Abrir configuración. Tras editar: Reiniciar.

| Opción | Valores |
|---|---|
| `cerrarPanelesTrasMinutos` | Cierra los paneles sin `precargar` tras ese tiempo ocultos (5). `0` = nunca. No actúa con `permitirMicrofono`, para no cortar una llamada |
| `hotkeys` | Ej.: `"F8"`, `"Alt+X"`, `"Control+Shift+W"` |
| `alEnviar` | `volver` (como estaba antes), `ver` (queda fija), `ocultar`, `quedarse` |
| `mostrarAlLlegarMensajeSegundos` | `0` apagado; `6` muestra el chat 6 s al llegar un mensaje |
| `usarGPU` | Prueba `false` si notas menos FPS |
| `ventana.opacidad` | `1` es lo más ligero |
| `permitirMicrofono` | `true` para notas de voz |

Agregar otra web: añade un elemento a `paneles` con `id`, `nombre`, `url` (https), `cajaDeTexto` (selectores CSS de donde se escribe) y, si quieres, su propia `hotkey`, `zoom` y `css`.

## Órdenes desde Ultron

Con la app abierta, otro programa puede ejecutar:

    INICIAR.bat --ver whatsapp
    INICIAR.bat --escribir discord
    INICIAR.bat --ocultar
    INICIAR.bat --siguiente
    INICIAR.bat --salir

`--ver` es la adecuada para voz. Con `--escribir`, Windows puede negarle el teclado a la ventana porque la orden no viene de una tecla pulsada; para escribir, usa F8.

## FPS

Oculta, la ventana no dibuja nada. Fija, solo se redibuja cuando cambia el chat. Además cede la CPU al juego y no usa animaciones. Aun así, el modo sin bordes y la RAM del panel (es un Chromium) tienen un costo que depende de la PC. Para medirlo: compara los FPS en la Herramienta de práctica con la app cerrada, oculta y fija.

---

# Para quien lo implemente

**Archivos:** `src/main.js` (modos, teclas, bandeja), `src/preload.js` (Enter, Esc, cursor), `src/foco.js` (devuelve el foco al juego), `src/estilos.js` (vista compacta), `test/smoke.js` (prueba con una página simulada).

**Ya probado (Linux, página simulada):** abrir, escribir, enviar una sola vez, cerrar, modo fijo, Esc, Enter vacío, mover, cambiar de panel, aviso temporal, guardar posición.

**Pendiente de probar en el PC real:**

1. `npm test` en Windows: añade las comprobaciones de que el foco vuelve al juego.
2. WhatsApp Web con sesión iniciada: que el cursor caiga en la caja y que la vista compacta oculte la lista. Si WhatsApp cambió su página, ajusta `cajaDeTexto` y `COMPACTO` en `src/estilos.js`. Lo mismo con Discord y Telegram.
3. En la Herramienta de práctica de LoL: F8, Enter, Esc y F9; que Enter no abra el chat de LoL; FPS en los tres estados.
4. Si LoL corre como administrador y las teclas no responden, probar la app con los mismos permisos.

**No añadir, por Vanguard:** AutoHotkey, teclas o clics simulados (SendInput), hooks de teclado o de DirectX, inyección de DLL, `OpenProcess` o lectura de memoria del juego, ni `setContentProtection` (ocultar la ventana de las capturas es una técnica típica de trampas).
**No añadir, por WhatsApp:** envío automático de mensajes; puede costar el bloqueo de la cuenta.
