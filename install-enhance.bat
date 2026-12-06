@echo off
cd /d "%~dp0"
title Mynah - Install AI Enhance (optional)
echo ============================================
echo   Optional: AI Enhance (Resemble Enhance)
echo   Mynah already has a built-in Enhance.
echo   This tries to add the AI version on top.
echo ============================================
echo.
set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo Run "Start Mynah.bat" once first.
    pause
    exit /b 1
)
"%VPY%" -m pip install --no-deps resemble-enhance
"%VPY%" -m pip install celluloid ptflops rich resampy tabulate pandas matplotlib omegaconf tqdm
"%VPY%" -m pip install torchvision --index-url https://download.pytorch.org/whl/cu128
"%VPY%" -m pip install deepspeed
echo.
echo Testing...
"%VPY%" -c "from resemble_enhance.enhancer.inference import enhance; print('OK')" && (
    echo.
    echo   AI Enhance installed! Restart Mynah - the Enhance box will say "AI".
) || (
    echo.
    echo   AI Enhance couldn't be installed on this PC - no problem.
    echo   Mynah keeps using its built-in Enhance. To undo, run:
    echo   .venv\Scripts\python.exe -m pip uninstall -y resemble-enhance
)
echo.
pause
