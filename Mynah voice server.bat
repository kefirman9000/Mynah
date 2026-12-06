@echo off
rem Starts Mynah without a window, so other apps (like the Local AI Coding Manager)
rem can speak with your saved voices. Close it from Task Manager, or just open Mynah:
rem the window takes over from it.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run "Start Mynah.bat" once first to finish setup.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" launch.py --server
