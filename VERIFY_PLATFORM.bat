@echo off
title BlockMed Platform Verification
cd /d "%~dp0"

echo ================================================================================
echo BlockMed Platform Verification
echo ================================================================================

set "MODE=%~1"
if "%MODE%"=="" set "MODE=--quick"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scripts\verify_platform.py %MODE% %2 %3
) else if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" scripts\verify_platform.py %MODE% %2 %3
) else (
    python scripts\verify_platform.py %MODE% %2 %3
)

echo.
pause
