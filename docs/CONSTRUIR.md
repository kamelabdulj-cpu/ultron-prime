# Construir la aplicación de Windows

`escritorio/construir.sh` arma la carpeta y `escritorio/instalador.nsi` crea el instalador con NSIS. Se hizo en Linux; en Windows funciona con Git Bash y NSIS.

La variable `PAQUETES` apunta a una carpeta con estos paquetes extraídos. Todos vienen de conda-forge, PyPI y npm, con su huella comprobada:

| Carpeta | Contenido | Versión |
|---|---|---|
| ew | electron (win-64) | 45.5.0 |
| rt | python, openssl, libsqlite, libffi, vc14_runtime y dependencias | 3.13.18 |
| wh | whisper.cpp, llvm-openmp | 1.9.6 |
| whl | aiohttp, psutil, qrcode (cp313, win_amd64) | 3.14.5, 7.2.2, 8.3.1 |
| koffi | koffi y @koromix/koffi-win32-x64 | ^3.5.1 |

    PAQUETES=/ruta bash escritorio/construir.sh
    cd escritorio && makensis instalador.nsi

Al subir de versión, cambia `escritorio/package.json`, `ultron/__init__.py` e `instalador.nsi`.
El instalador no está firmado: hace falta un certificado de firma de código de pago para evitar el aviso de Windows.

`adb.exe` no está en el repositorio: antes de construir, copia las [platform-tools de Android](https://developer.android.com/tools/releases/platform-tools) en `modulos/cyberhud/adb/`. `INSTALAR.bat` lo hace solo, con la lista de `escritorio/piezas.json`.
