@echo off
cd /d "%~dp0"
where node >nul 2>nul || (echo Falta Node.js. Instala la version LTS desde https://nodejs.org y vuelve a abrir este archivo. & pause & exit /b 1)
call npm install || (echo Fallo la instalacion. & pause & exit /b 1)
call npx install-electron || (echo No se pudo descargar Electron. & pause & exit /b 1)
echo.
echo Probando...
call npm test || (echo La prueba fallo: copia este texto en el chat. & pause & exit /b 1)
echo.
echo Listo. Abre INICIAR.bat
pause
