# Informe técnico: batería de los FIDDLER Z FD-HPGAT01

27/12/2026, en Windows 11 Home (10.0.26300). Todo se leyó; no se escribió nada en el aparato.

## Resultado
- **Por el receptor USB de 2.4 GHz no se puede leer la batería.** ULTRON muestra «Sin dato» y el motivo. No estima.
- **Por Bluetooth, Windows publica la batería de los auriculares que la informan** (perfil manos libres, saltos de 10 %) y el motor la lee. **Sin verificar con los Fiddler:** no están emparejados por Bluetooth con ese nombre.

## Identificación
| Dato | Valor |
|---|---|
| VID/PID, revisión | `4C4A:4155`, `REV_0100` |
| Fabricante / producto según el aparato | «Jieli Technology» / «FD-HPGAT01 5.3» |
| USB | 1.1, velocidad completa, 100 mA |
| MI_00 | control de audio (`usbaudio`, Microsoft) |
| MI_01 | altavoz, isócrono 0x03, 48 kHz, estéreo, 16 bits |
| MI_02 | micrófono, isócrono 0x83, 48 kHz, mono |
| MI_03 | HID (`HidUsb`), interrupción IN 0x82, descriptor de 51 bytes |

`4C4A:4155` es el identificador de fábrica del SDK de Jieli y lo comparten productos distintos ([hilo del núcleo Linux](https://www.mail-archive.com/debian-bugs-dist@lists.debian.org/msg2060872.html)). Por eso el motor exige también el nombre.

## Métodos probados
| Método | Resultado |
|---|---|
| Batería de Windows para el receptor | no existe la propiedad |
| Descriptor HID | página 0x000C uso 1: 16 botones que ocupan los 16 bits. Sin salida, sin «feature», sin página de fabricante ni de batería |
| `HidD_GetFeature` / `HidD_GetInputReport` | error 1 / error 31 |
| Escucha pasiva de 45 s | 0 informes (no se pulsó ningún botón) |
| Programas de otros | lo marcan como no compatible: [Wireless-Device-Battery-Monitor](https://github.com/ferloom/Wireless-Device-Battery-Monitor/issues/339), [BatteryBar](https://github.com/RonRealiza/BatteryBar/issues/82) |
| Lectura del Graphite 2 Pro (mismo VID/PID) | usa una página de fabricante FF22 que este receptor no tiene |

No se probó a enviar comandos de fabricante a ciegas: el mismo chip acepta por USB órdenes de actualización de su programa.

Windows guarda un 60 % del 16/10/2026 de un Bluetooth llamado «TWS», hoy desconectado. No se muestra: es viejo y no consta que sea este aparato.

## Alternativas
1. Emparejar los Fiddler por Bluetooth con el PC y usarlos así cuando interese ver la batería (el sonido por Bluetooth tiene más retardo).
2. El aviso de batería baja de los propios auriculares.

## Headset Battery Engine
`ultron/auriculares.py`. Lo llama el ciclo de `contexto.py`, que ya existía: sin hilo, proceso ni gestor nuevos. Mira cada 20 s con auriculares, 40 s sin ellos y 120 s en partida. ULTRON no tiene ningún «Resource Manager»: ese papel lo hacen `contexto.py` y el perfil Gaming.
- Avisos a 20, 10 y 5 %, configurables en Dispositivos. Uno por nivel; se rearma al subir 5 puntos y recuerda lo avisado al reiniciar. No avisa con lecturas de más de 3 horas.
- Se ve en el panel lateral, Dispositivos y CyberHUD (añadido desde `puente.py`; la v3 sigue sin cambios).
- Otro modelo: una entrada en `RECEPTORES`, con función `leer` si su protocolo está documentado.

## Validación
| Prueba | Tipo | Resultado |
|---|---|---|
| Detección del receptor | real | correcta |
| Consumo, 1000 lecturas | real | 2,6 ms de CPU por lectura; cada 20 s, 0,013 % de un núcleo; +276 KB; sin hilos ni manejadores nuevos |
| Indicador en ULTRON y CyberHUD | real sin dato; el porcentaje, con datos simulados | correcto |
| Avisos sin repetir, umbrales, reconexión | simulado | correcto |
| Porcentaje real por Bluetooth | — | **sin probar** |
| Desenchufar y volver a enchufar el receptor | — | **sin probar** |
| Durante una partida de League | — | **sin probar** |
