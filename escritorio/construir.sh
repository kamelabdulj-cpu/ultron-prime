#!/bin/bash
# Construye la app de Windows desde Linux. Requiere los paquetes de /tmp/c (ver docs/CONSTRUIR.md), makensis y resedit.
set -e
C=${PAQUETES:-/tmp/c}; R=$(cd "$(dirname "$0")/.." && pwd); O=$R/construido/app; rm -rf "$R/construido"; mkdir -p "$O"
cp -r $C/ew/Library/lib/electron/. "$O/"; rm -f "$O/version" "$O/resources/default_app.asar"
find "$O/locales" -type f ! -name 'es*.pak' ! -name 'en-US.pak' -delete; mv "$O/electron.exe" "$O/ULTRON PRIME.exe"
node "$R/escritorio/sellar.js" "$O/ULTRON PRIME.exe"
S=$O/resources; mkdir -p $S/app $S/nucleo $S/whisper $S/python/DLLs
cp "$R"/escritorio/{package.json,principal.js,ventana.js,puente.js,musica.js,musica_previa.js,red.js,espera.html,espera.js,icono.ico,icono.png} $S/app/
(cd "$R" && git archive HEAD tron.py ultron interfaz modulos pruebas | tar x -C $S/nucleo); rm -rf $S/nucleo/pruebas/escritorio.js $S/nucleo/modulos/overlay/{package-lock.json,INSTALAR.bat,INICIAR.bat}
mkdir -p $S/nucleo/modulos/overlay/node_modules/@koromix; cp -r $C/koffi/node_modules/koffi $S/nucleo/modulos/overlay/node_modules/; cp -r $C/koffi/node_modules/@koromix/koffi-win32-x64 $S/nucleo/modulos/overlay/node_modules/@koromix/
P=$C/rt; cp $P/python.exe $P/pythonw.exe $P/python3.dll $P/python313.dll $P/vcruntime140*.dll $P/msvcp140.dll $P/zlib.dll $P/LICENSE_PYTHON.txt $S/python/ 2>/dev/null || true
cp $P/DLLs/*.pyd $S/python/DLLs/; rm -f $S/python/DLLs/_t{kinter,estcapi,est*}*.pyd $S/python/DLLs/_ctypes_test.pyd
for d in libcrypto-3-x64 libssl-3-x64 sqlite3 ffi-8 ffi-7 ffi liblzma libbz2 bzip2 libexpat libmpdec-4 mpdec zlib; do for q in $P/Library/bin $P; do [ -f $q/$d.dll ] && cp -n $q/$d.dll $S/python/; done; done
cp -r $P/Lib $S/python/Lib; (cd $S/python/Lib && rm -rf test idlelib tkinter turtledemo ensurepip lib2to3 site-packages/* pydoc_data; find . -name __pycache__ -prune -exec rm -rf {} +)
for w in $C/whl/*.whl; do unzip -q -o $w -d $S/python/Lib/site-packages; done
cp $P/Library/ssl/cacert.pem $S/python/
cp $C/wh/Library/bin/{whisper-cli.exe,whisper.dll,ggml.dll,ggml-base.dll,ggml-cpu.dll,libomp.dll} $S/whisper/; cp $P/{vcruntime140.dll,vcruntime140_1.dll,msvcp140.dll,vcomp140.dll} $S/whisper/
cp "$R/LEEME.txt" "$O/"; du -sh "$O"
