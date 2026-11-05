#!/usr/bin/env python3
"""
Cross-Platform Universal Launcher for Self-Healing Federated Oncology Platform
Works seamlessly on Windows, macOS, and Linux.
Usage: python start.py
"""

import os
import sys
import time
import subprocess
import webbrowser
import urllib.request
import urllib.error

# Ensure UTF-8 stdout encoding on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

PORT = int(os.environ.get("PORT", 8000))
ROOT_DIR = os.path.abspath(os.path.dirname(__file__))

print("=" * 80)
print("[+] STARTING SELF-HEALING BLOCKCHAIN FEDERATED ONCOLOGY PLATFORM")
print("=" * 80)
print(f"OS Platform: {sys.platform}")
print(f"Working Directory: {ROOT_DIR}\n")

# 1. Detect Virtual Environment Python Executable
def find_python_executable():
    candidates = [
        # Windows venv
        os.path.join(ROOT_DIR, ".venv", "Scripts", "python.exe"),
        os.path.join(ROOT_DIR, "venv", "Scripts", "python.exe"),
        # Unix/macOS venv
        os.path.join(ROOT_DIR, ".venv", "bin", "python"),
        os.path.join(ROOT_DIR, "venv", "bin", "python"),
        # Current runtime
        sys.executable
    ]
    for c in candidates:
        if os.path.exists(c) and os.access(c, os.X_OK):
            return c
    return sys.executable

python_bin = find_python_executable()
print(f"[Launcher] Using Python Runtime: {python_bin}")

# 2. Check essential packages
try:
    check_cmd = [python_bin, "-c", "import fastapi, uvicorn, numpy; print('OK')"]
    out = subprocess.check_output(check_cmd, cwd=ROOT_DIR).decode().strip()
    if "OK" not in out:
        raise Exception("Missing packages")
    print("[OK] Core dependencies verified (FastAPI, Uvicorn, NumPy).\n")
except Exception:
    print("[*] Installing required dependencies...")
    subprocess.check_call([python_bin, "-m", "pip", "install", "fastapi", "uvicorn", "numpy", "matplotlib"], cwd=ROOT_DIR)

# 2b. Ensure React Frontend build is ready
frontend_dist = os.path.join(ROOT_DIR, "frontend", "dist")
frontend_dir = os.path.join(ROOT_DIR, "frontend")
if os.path.exists(frontend_dir) and not os.path.exists(frontend_dist):
    print("[*] Compiling React dashboard bundle...")
    try:
        subprocess.check_call(["npm", "run", "build"], cwd=frontend_dir, shell=True)
        print("[OK] React frontend built successfully.\n")
    except Exception as e:
        print(f"[!] React build skipped ({e}). Falling back to static dashboard.\n")

# 3. Launch Server Process
server_cmd = [
    python_bin, "-m", "uvicorn", "src.server:app",
    "--host", "0.0.0.0",
    "--port", str(PORT)
]

print(f"[*] Launching FastAPI Server on http://localhost:{PORT}...")
server_proc = subprocess.Popen(server_cmd, cwd=ROOT_DIR)

# 4. Wait for Server Health & Auto-Launch Default Browser
def wait_and_open_browser(max_retries=30):
    url = f"http://localhost:{PORT}/api/status"
    for i in range(max_retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "HealthCheck"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    app_url = f"http://localhost:{PORT}/"
                    print(f"\n[+] Platform is LIVE at {app_url}")
                    print(f"[+] Interactive OpenAPI / Swagger Docs at: http://localhost:{PORT}/docs")
                    print("[+] Opening clinical research dashboard in your default browser...\n")
                    webbrowser.open(app_url)
                    return True
        except Exception:
            time.sleep(0.5)
    print(f"⚠️ Server startup check timed out. Please visit http://localhost:{PORT}/ manually.")
    return False

try:
    wait_and_open_browser()
    server_proc.wait()
except KeyboardInterrupt:
    print("\n[Launcher] Shutting down platform gracefully...")
    server_proc.terminate()
    try:
        server_proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        server_proc.kill()
    print("[Launcher] Platform stopped.")
    sys.exit(0)
