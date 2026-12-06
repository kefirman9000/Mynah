@echo off
setlocal
cd /d "%~dp0"
title Mynah - Install Qwen3-TTS engine (one time)
echo ============================================
echo   Qwen3-TTS engine for Mynah (optional)
echo   Downloads about 3 GB. Takes 5-15 minutes.
echo ============================================
echo.

set "PY="
for %%V in (3.11 3.12 3.10) do (
    if not defined PY (
        py -%%V --version >nul 2>&1 && set "PY=py -%%V"
    )
)
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python not found. Install Python 3.11 from python.org first.
    pause
    exit /b 1
)

if not exist ".venv-qwen\Scripts\python.exe" (
    echo Creating a separate install for Qwen3-TTS...
    %PY% -m venv .venv-qwen || goto :fail
)
set "QPY=.venv-qwen\Scripts\python.exe"
"%QPY%" -m pip install --upgrade pip wheel setuptools || goto :fail

echo.
echo Installing PyTorch (CUDA 12.8, works with RTX 50-series)...
"%QPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :fail

echo.
echo Installing Qwen3-TTS...
"%QPY%" -m pip install qwen-tts soundfile "numpy<2.3" || goto :fail

echo.
echo Testing...
"%QPY%" -c "from qwen_tts import Qwen3TTSModel; print('Qwen3-TTS OK')" || goto :fail

echo.
echo ============================================
echo   Done! In Mynah, pick "Qwen3-TTS" as the engine.
echo   (The first time it downloads the voice model, a few GB.)
echo ============================================
pause
exit /b 0

:fail
echo.
echo [ERROR] Qwen3-TTS couldn't be installed - scroll up to see why.
echo Mynah still works with the Chatterbox engines. You can run this again to retry.
pause
exit /b 1
