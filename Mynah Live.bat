@echo off
rem Just the live voice: talk in another voice, or use it as a microphone in calls.
rem Opens faster than Mynah and uses less graphics memory (the big speech model is not loaded).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run "Start Mynah.bat" once first to finish setup.
    pause
    exit /b 1
)
rem an update changed the packages Mynah needs: install them first
fc /b requirements.txt ".venv\installed-requirements.txt" >nul 2>&1 || call setup.bat quiet
if errorlevel 1 exit /b 1
start "" ".venv\Scripts\pythonw.exe" launch.py --live
