@echo off
title BlockMed Federation Launcher (Sites A, B, C)
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo Starting independent local research nodes via supervisor...
"%PY%" -m src.federation.supervisor start
echo.
echo Current node status:
"%PY%" -m src.federation.supervisor status
echo Ensure the main coordinator (port 8000) is running via START_RESEARCH.bat.
pause
