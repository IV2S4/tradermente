@echo off
chcp 65001 >nul
cd /d "%~dp0"
title TraderMente
if not exist .env copy .env.ejemplo .env >nul
python bot.py
if not errorlevel 1 exit /b
echo.
echo Se detuvo. Mandale a Claude lo que dice arriba.
pause
