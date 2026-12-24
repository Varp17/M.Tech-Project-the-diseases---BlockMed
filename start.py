#!/usr/bin/env python3
"""Build and launch the local BlockMed research platform.

The server requires a local user account by default. Bind to loopback and
require an explicit host setting for access from another machine.
"""

import argparse
import json
import os
import queue
import threading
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
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js executable not found")
    subprocess.run([node, "node_modules/vite/bin/vite.js", "build"], cwd=frontend, check=True)


def prepare_research_stack(env, python_bin):
    chain = ROOT_DIR / "blockchain"
    manifest = chain / "deployments/local-stack.json"
    rpc = "http://127.0.0.1:18545"
    node = shutil.which("node")
    if not (chain / "node_modules/ganache").is_dir():
        subprocess.run([shutil.which("npm.cmd" if os.name == "nt" else "npm"),
                        "ci", "--omit=optional", "--ignore-scripts"], cwd=chain, check=True)
    env.update(BLOCKMED_BLOCKCHAIN_RPC_URL=rpc, BLOCKMED_BLOCKCHAIN_MANIFEST=str(manifest))
    env["BLOCKMED_LOCAL_MIRROR"] = "1"
    env.setdefault("BLOCKMED_IMAGE_MODEL_DIR", str(ROOT_DIR / "artifacts/pneumonia-public-v2"))
    process = subprocess.Popen([node, "scripts/local-chain.mjs", "--port", "18545"],
                               cwd=chain, stdout=subprocess.PIPE, text=True,
                               creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0)
    try:
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
        try:
            message = ready.get(timeout=30)
        except queue.Empty as error:
            raise RuntimeError("Timed out waiting for the development EVM") from error
        if "BlockMed development EVM" not in message:
            raise RuntimeError("Local EVM failed to start. Check port 18545 and chain-data.")
        if not manifest.exists():
            subprocess.run([node, "scripts/deploy.mjs", "--rpc", rpc, "--output", str(manifest)],
                           cwd=chain, check=True, timeout=90)
        subprocess.run([python_bin, "-c",
                        "from src.blockchain_client import BlockchainRegistryClient as B; "
                        "from src.image_engine import ConfiguredResearchImageEngine as I; "
                        "b=B.from_environment().status(); i=I.from_environment().status(); "
                        "print(b,i); raise SystemExit(0 if b['connected'] and i['available'] else 1)"],
                       cwd=ROOT_DIR, env=env, check=True, timeout=90)
        return process
    except BaseException:
        stop_server(process)
        raise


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
    parser.add_argument("--research-stack", action="store_true", help="Start persistent local EVM and verified research image model")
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
        print(f"Startup preparation failed: {exc}", file=sys.stderr)
        return 1
    startup_id = uuid4().hex
    server_environment = {**os.environ, "BLOCKMED_STARTUP_ID": startup_id}
    if args.image_model:
        server_environment["BLOCKMED_IMAGE_MODEL_DIR"] = str(args.image_model.resolve())
    chain = process = None
    try:
        if args.research_stack:
            chain = prepare_research_stack(server_environment, python_bin)
        if args.check:
            print("Runtime and dashboard build verified.")
            return 0
        process = subprocess.Popen(
            [python_bin, "-m", "uvicorn", "src.server:app", "--host", args.host, "--port", str(args.port)],
            cwd=ROOT_DIR, env=server_environment,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        url = wait_for_server(process, args.host, args.port, startup_id=startup_id)
        print(f"BlockMed research dashboard: {url}\nAPI documentation: {url}/docs", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        return process.wait()
    except KeyboardInterrupt:
        return 0
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        if process is not None:
            stop_server(process)
        if chain is not None:
            stop_server(chain)


if __name__ == "__main__":
    raise SystemExit(main())
