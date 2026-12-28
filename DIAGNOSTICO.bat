@echo off
chcp 65001 >nul
title Probar ULTRON
cd /d "%~dp0"
set "P=%LOCALAPPDATA%\Programs\ULTRON PRIME\resources\python\python.exe"
if not exist "%P%" (
  echo Instala primero ULTRON PRIME.
  pause
  exit /b 1
)
"%P%" pruebas\comprobar_pc.py
pause
