@echo off
cd /d "%~dp0"
title Mynah - Update
set "PYX=.venv\Scripts\python.exe"
if not exist "%PYX%" set "PYX=py -3"
%PYX% updater.py %*
echo.
pause
