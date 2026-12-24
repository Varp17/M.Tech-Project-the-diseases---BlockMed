@echo off
title Stop BlockMed Federation Nodes
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo Stopping verified BlockMed federation node processes (preserving local storage)...
"%PY%" -m src.federation.supervisor stop
echo Done.
pause
