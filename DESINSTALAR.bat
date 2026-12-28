@echo off
chcp 65001 >nul
title Desinstalar ULTRON PRIME
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "escritorio\instalar.ps1" -Desinstalar
pause
