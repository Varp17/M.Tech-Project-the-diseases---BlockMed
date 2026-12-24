@echo off
title Verify BlockMed Federation Demo
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

"%PY%" scripts\run_federation_demo.py
pause
