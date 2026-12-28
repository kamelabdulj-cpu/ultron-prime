@echo off
chcp 65001 >nul
title Instalar ULTRON PRIME
cd /d "%~dp0"
if not exist "escritorio\instalar.ps1" (
  echo Descomprime primero toda la carpeta y abre INSTALAR.bat desde dentro.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "escritorio\instalar.ps1" %*
if errorlevel 1 pause
