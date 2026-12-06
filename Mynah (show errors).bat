@echo off
cd /d "%~dp0"
title Mynah - with error messages
echo Starting Mynah with this window open so you can see any errors...
echo.
".venv\Scripts\python.exe" launch.py --console
echo.
echo Mynah closed. If something went wrong, the details are above and in log.txt
pause
