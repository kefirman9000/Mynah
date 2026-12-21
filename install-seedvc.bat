@echo off
setlocal
cd /d "%~dp0"
title Mynah - Install the Seed-VC voice changer (one time)
echo ============================================
echo   Seed-VC voice changer for Mynah (optional)
echo   A second voice changer model: often sounds
echo   closer to the new voice, and can do singing.
echo   Downloads about 3 GB. Takes 5-15 minutes.
echo ============================================
echo.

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
    echo [ERROR] Python not found. Install Python 3.11 from python.org first.
    pause
    exit /b 1
)

if not exist ".venv-seedvc\Scripts\python.exe" (
    echo Creating a separate install for Seed-VC...
    %PY% -m venv .venv-seedvc || goto :fail
)
set "SPY=.venv-seedvc\Scripts\python.exe"
"%SPY%" -m pip install --upgrade pip wheel setuptools || goto :fail

echo.
echo Getting Seed-VC...
if not exist "seed-vc\seed_vc_wrapper.py" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $z=Join-Path $env:TEMP 'seed-vc.zip'; Invoke-WebRequest -UseBasicParsing 'https://github.com/Plachtaa/seed-vc/archive/51383efd921027683c89e5348211d93ff12ac2a8.zip' -OutFile $z; $t=Join-Path $env:TEMP 'seed-vc-x'; if (Test-Path $t) { Remove-Item -Recurse -Force $t }; Expand-Archive $z $t; $d=Get-ChildItem $t | Select-Object -First 1; if (Test-Path 'seed-vc') { Remove-Item -Recurse -Force 'seed-vc' }; Move-Item $d.FullName 'seed-vc'; Remove-Item $z" || goto :fail
)

echo.
echo Installing PyTorch (CUDA 12.8, works with RTX 50-series)...
"%SPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :fail

echo.
echo Installing what Seed-VC needs...
"%SPY%" -m pip install "numpy<2" scipy librosa soundfile munch einops pydub pyyaml tqdm matplotlib accelerate "huggingface-hub>=0.28.1" "transformers==4.46.3" descript-audio-codec || goto :fail

echo.
echo Testing...
"%SPY%" -c "import sys; sys.path.insert(0, 'seed-vc'); import seed_vc_wrapper; print('Seed-VC OK')" || goto :fail

echo.
echo ============================================
echo   Done! In Mynah's voice changer, pick "Seed-VC" as the model,
echo   or open Live mic and pick "Another voice, live".
echo   (The first time, it downloads its models, about 1.5 GB.)
echo ============================================
pause
exit /b 0

:fail
echo.
echo [ERROR] Seed-VC couldn't be installed - scroll up to see why.
echo Mynah's own voice changer still works. You can run this again to retry.
pause
exit /b 1
