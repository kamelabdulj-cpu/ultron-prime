# CyberHUD en el TV Box

- `lol_hud_bridge.py`, `cyberhud_common.py`, `dashboard.html` y `remote.html` son la v3 **sin cambios**. Para actualizarla, reemplaza esos cuatro.
- `puente.py` la adapta a ULTRON: la tele la maneja ULTRON, la música llega por `musica.ps1`, y no hay teclas simuladas.
- `tele/` es la app del TV Box (`com.ultron.cyberhud`). Se construye con `python tele/construir.py` (JDK 17 y Android SDK).
- El TV Box entra por un túnel de ADB (`adb reverse`), sin abrir puertos en el PC. El icono de la tele solo carga con ULTRON encendido.
- Datos y claves: en la carpeta `cyberhud` de los datos de ULTRON, copiados de `%APPDATA%\CyberHUD` la primera vez. Se cambian en ULTRON > CyberHUD.

Mando: izquierda y derecha cambian de escena; arriba y abajo, el brillo; OK actúa sobre la escena; Atrás sale.
Atajos del PC: Ctrl+Alt+F9 siguiente, Ctrl+Alt+F10 rotación, Ctrl+Alt+F8 pomodoro.
