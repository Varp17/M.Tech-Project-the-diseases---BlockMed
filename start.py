#!/usr/bin/env python3
"""Build and launch the local BlockMed research platform.

The server requires a local user account by default. Bind to loopback and
require an explicit host setting for access from another machine.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from uuid import uuid4


ROOT_DIR = Path(__file__).resolve().parent


def find_python_executable():
    for folder, executable in ((".venv/Scripts", "python.exe"), ("venv/Scripts", "python.exe"),
                               (".venv/bin", "python"), ("venv/bin", "python")):
        candidate = ROOT_DIR / folder / executable
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def prepare_frontend():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Node.js/npm is required to build the dashboard. Install Node.js, then launch again.")
    frontend = ROOT_DIR / "frontend"
    if not (frontend / "node_modules" / "vite").is_dir():
        subprocess.run([npm, "ci"], cwd=frontend, check=True)
    # Rebuild every start: a stale dist folder otherwise silently serves old UI.
    subprocess.run([npm, "run", "build"], cwd=frontend, check=True)


def wait_for_server(process, host, port, timeout=30, startup_id=None):
    address = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    address = f"[{address}]" if ":" in address else address
    base_url = f"http://{address}:{port}"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"API process exited with code {process.returncode}; inspect the startup error above.")
        try:
            with urllib.request.urlopen(base_url + "/api/health", timeout=1) as response:
                payload = json.load(response)
            own_service = (payload.get("startup_id") == startup_id if startup_id is not None
                           else payload.get("process_id") == process.pid)
            if payload.get("status") == "OPERATIONAL" and own_service:
                return base_url
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(0.25)
    raise RuntimeError("API startup timed out; inspect the server output above.")


def stop_server(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        # The venv executable is a redirector on Windows. Stop its process
        # group first, then the owned tree if graceful shutdown is unavailable.
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
            process.wait(timeout=5)
            return
        except (OSError, subprocess.TimeoutExpired):
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main():
    parser = argparse.ArgumentParser(description="Launch BlockMed's local research dashboard")
    parser.add_argument("--host", default=os.environ.get("BLOCKMED_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--image-model", type=Path, help="Load an explicitly selected verified research image bundle")
    parser.add_argument("--check", action="store_true", help="Verify runtime and build dashboard, then exit")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if args.image_model and not all((args.image_model / name).is_file() for name in ("manifest.json", "weights.pt")):
        parser.error("--image-model must point to a bundle with manifest.json and weights.pt")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    python_bin = find_python_executable()
    try:
        subprocess.run(
            [python_bin, "-c", "import fastapi, uvicorn, numpy, PIL, pydantic, multipart"],
            cwd=ROOT_DIR, check=True,
        )
        prepare_frontend()
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"Startup preparation failed: {exc}\nInstall Python dependencies with:\n"
              f'  "{python_bin}" -m pip install -r requirements.txt', file=sys.stderr)
        return 1
    if args.check:
        print("Runtime and dashboard build verified.")
        return 0
    startup_id = uuid4().hex
    server_environment = {**os.environ, "BLOCKMED_STARTUP_ID": startup_id}
    if args.image_model:
        server_environment["BLOCKMED_IMAGE_MODEL_DIR"] = str(args.image_model.resolve())
    process = subprocess.Popen(
        [python_bin, "-m", "uvicorn", "src.server:app", "--host", args.host, "--port", str(args.port)],
        cwd=ROOT_DIR, env=server_environment,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    try:
        url = wait_for_server(process, args.host, args.port, startup_id=startup_id)
        print(f"BlockMed research dashboard: {url}\nAPI documentation: {url}/docs", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        return process.wait()
    except KeyboardInterrupt:
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        stop_server(process)


if __name__ == "__main__":
    raise SystemExit(main())
