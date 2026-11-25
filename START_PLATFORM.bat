@echo off
title Self-Healing Federated Oncology Platform
cd /d "%~dp0"

echo ================================================================================
echo Starting Self-Healing Federated Oncology Platform
echo ================================================================================

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" start.py %*
) else if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" start.py %*
) else (
    python start.py %*
)

pause
