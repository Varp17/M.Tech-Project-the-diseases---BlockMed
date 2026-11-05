#!/usr/bin/env bash
# macOS & Linux 1-Click Launcher for Self-Healing Federated Oncology Platform
set -e
cd "$(dirname "$0")"

echo "================================================================================"
echo "Starting Self-Healing Federated Oncology Platform"
echo "================================================================================"

if [ -f ".venv/bin/python" ]; then
    .venv/bin/python start.py
elif [ -f ".venv/Scripts/python.exe" ]; then
    .venv/Scripts/python.exe start.py
elif [ -f "venv/bin/python" ]; then
    venv/bin/python start.py
elif [ -f "venv/Scripts/python.exe" ]; then
    venv/Scripts/python.exe start.py
else
    python3 start.py || python start.py
fi
