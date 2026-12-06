@echo off
setlocal
cd /d "%~dp0"
title Mynah - Setup

echo ============================================
echo   Mynah - one-time setup
echo ============================================
echo.

rem ---- find Python 3.11 (best supported), else 3.10/3.12, else default python
set "PY="
for %%V in (3.11 3.10 3.12) do (
    if not defined PY (
        py -%%V --version >nul 2>&1 && set "PY=py -%%V"
    )
)
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python not found. Install Python 3.11 from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH" during setup, then run this again.
    pause
    exit /b 1
)
echo Using: %PY%
%PY% --version

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Creating virtual environment...
    %PY% -m venv .venv || goto :fail
)
set "VPY=.venv\Scripts\python.exe"

"%VPY%" -m pip install --upgrade pip wheel setuptools || goto :fail

echo.
echo Installing PyTorch with CUDA 12.8 (supports RTX 50-series)...
"%VPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :fail

echo.
echo Installing Chatterbox TTS (without its old torch pin)...
"%VPY%" -m pip install --no-deps chatterbox-tts==0.1.7 || goto :fail

echo.
echo Installing remaining libraries...
"%VPY%" -m pip install -r requirements.txt || goto :fail

echo.
copy /y requirements.txt ".venv\installed-requirements.txt" >nul

echo Checking GPU...
"%VPY%" -c "import torch; ok=torch.cuda.is_available(); print('CUDA OK:', ok, torch.cuda.get_device_name(0) if ok else '(will run on CPU - slower)')"

echo.
echo ============================================
echo   Setup finished!
echo ============================================
if not "%~1"=="quiet" pause
exit /b 0

:fail
echo.
echo [ERROR] Setup failed - scroll up to see which step. Run setup.bat again to retry.
pause
exit /b 1
