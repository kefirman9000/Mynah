@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto :setup
rem re-run setup automatically if an update changed the required packages
fc /b requirements.txt ".venv\installed-requirements.txt" >nul 2>&1 || goto :setup
goto :launch

:setup
echo Setting things up (first time takes 5-10 minutes)...
echo.
call setup.bat quiet
if errorlevel 1 exit /b 1

:launch
start "" ".venv\Scripts\pythonw.exe" launch.py
