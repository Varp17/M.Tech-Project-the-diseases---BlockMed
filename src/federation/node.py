"""Lightweight independent OS-process research node (no PyTorch import required).

Registers with the coordinator, persists its machine token locally inside its
assigned storage directory, and sends periodic heartbeats over loopback HTTP.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.federation.credential_store import FederationCredentialStore, CredentialError
from src.federation.configuration import (
    DEFAULT_COORDINATOR_URL,
    SOFTWARE_VERSION,
    ensure_node_directories,
)
from src.federation.node_server import start_node_http_server


from src.federation.node_client import _local_http


def _http_post_json(
    url: str,
    payload: dict,
    *,
    headers: Optional[dict[str, str]] = None,
    timeout_s: float = 5.0,
) -> tuple[int, dict]:
    from urllib.parse import urlsplit

    destination = urlsplit(url)
    if (
        destination.scheme != "http"
        or destination.hostname not in ("127.0.0.1", "localhost")
        or destination.username
    ):
        raise ValueError("Local coordinator URL required")
    data = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    if "Origin" not in req_headers:
        from urllib.parse import urlparse

        parsed = urlparse(url)
        req_headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with _local_http().open(req, timeout=timeout_s) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {"detail": raw}


def _atomic_write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def run_node(
    *,
    node_id: str,
    site_name: str,
    port: int,
    storage_dir: Path,
    coordinator_url: str = DEFAULT_COORDINATOR_URL,
    heartbeat_interval_s: float = 10.0,
    enrollment_token: Optional[str] = None,
) -> int:
    import uuid
    from datetime import datetime, timezone

    dirs = ensure_node_directories(storage_dir)
    token_file = dirs["database"] / "node_token.json"
    store = FederationCredentialStore(dirs["database"])
    pid_file = dirs["database"] / "node.pid"
    meta_file = dirs["database"] / "node.meta.json"
    launch_id = str(uuid.uuid4())

    stop_event = threading.Event()
    node_state: dict = {
        "connection_state": "ENROLLING",
        "last_accepted_heartbeat": None,
        "storage_ready": True,
    }

    def _handle_stop(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    token: Optional[str] = None
    callback = None
    try:
        store.verify_storage_available()
        enrollment_token = enrollment_token or store.load(node_id, "enrollment")
        if not enrollment_token and token_file.exists():

            def validate_legacy(value):
                code, _ = _http_post_json(
                    f"{coordinator_url.rstrip('/')}/api/federation/nodes/{node_id}/heartbeat",
                    {"status": "DEGRADED"},
                    headers={"X-Node-Token": value},
                )
                return code == 200

            store.migrate(node_id, "hospital", token_file, validate_legacy)
        saved = None if enrollment_token else store.load(node_id, "hospital")
        if saved and not enrollment_token:
            if saved.startswith("["):
                token, callback = json.loads(saved)
            else:
                token = callback = saved
    except (CredentialError, OSError, ValueError):
        print("CREDENTIAL_RECOVERY_REQUIRED", flush=True)
        return 1

    # Bind the real authenticated loopback HTTP listener BEFORE writing PID/metadata.
    # A duplicate launch or port conflict will fail here without disturbing a running node.
    try:
        http_server, _ = start_node_http_server(
            node_id=node_id,
            site_name=site_name,
            host="127.0.0.1",
            port=port,
            token_provider=lambda: callback,
            state_provider=lambda: dict(node_state),
        )
    except OSError as exc:
        print(
            f"[{node_id}] Failed to bind HTTP listener on 127.0.0.1:{port}: {exc}",
            flush=True,
        )
        return 1

    bound_port = http_server.server_address[1]
    meta = {
        "node_id": node_id,
        "site_name": site_name,
        "pid": os.getpid(),
        "host": "127.0.0.1",
        "port": bound_port,
        "launch_id": launch_id,
        "executable": sys.executable,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_write_json(meta_file, meta)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    try:
        if not token:
            reg_payload = {
                "node_id": node_id,
                "site_name": site_name,
                "host": "127.0.0.1",
                "port": bound_port,
                "software_version": SOFTWARE_VERSION,
                "supported_tasks": ["pneumonia"],
                "resources": {"device": "cpu", "pid": os.getpid()},
            }
            reg_headers = (
                {"X-Enrollment-Token": enrollment_token} if enrollment_token else {}
            )
            for _ in range(10):
                if stop_event.is_set():
                    return 0
                try:
                    status, body = _http_post_json(
                        f"{coordinator_url.rstrip('/')}/api/federation/nodes/register",
                        reg_payload,
                        headers=reg_headers,
                    )
                    if status in (200, 201) and body.get("node_token"):
                        token = body["node_token"]
                        callback = body["callback_token"]
                        store.save(node_id, "hospital", json.dumps([token, callback]))
                        store.delete(node_id, "enrollment")
                        if token_file.is_file() and not token_file.is_symlink():
                            token_file.unlink()
                        node_state["connection_state"] = "PENDING_APPROVAL"
                        break
                    if status in (401, 403):
                        node_state["connection_state"] = "AUTHENTICATION_FAILED"
                        store.delete(node_id, "enrollment")
                        print(
                            f"[{node_id}] Enrollment rejected (HTTP {status})",
                            flush=True,
                        )
                        break
                    if status == 409:
                        node_state["connection_state"] = "ERROR"
                        store.delete(node_id, "enrollment")
                        print(
                            f"[{node_id}] Already registered without local token file.",
                            flush=True,
                        )
                        break
                except CredentialError:
                    print("CREDENTIAL_RECOVERY_REQUIRED", flush=True)
                    return 1
                except Exception as exc:
                    node_state["connection_state"] = "RECONNECTING"
                    print(f"[{node_id}] Registration retry", flush=True)
                stop_event.wait(2.0)

        if not token:
            print(f"[{node_id}] Failed to obtain node token; exiting.", flush=True)
            return 1

        print(
            f"[{node_id}] Listener bound on 127.0.0.1:{bound_port} (PID={os.getpid()}) -> {coordinator_url}",
            flush=True,
        )
        while not stop_event.is_set():
            try:
                hb_payload = {
                    "status": "ONLINE",
                    "resources": {"device": "cpu", "pid": os.getpid()},
                }
                status, body = _http_post_json(
                    f"{coordinator_url.rstrip('/')}/api/federation/nodes/{node_id}/heartbeat",
                    hb_payload,
                    headers={"X-Node-Token": token},
                )
                if status == 200:
                    if body.get("rotation_offer"):
                        offer = body["rotation_offer"]
                        bundle = store.rotation_bundle(node_id, offer)
                        new_token, new_callback = json.loads(bundle)
                        store.save(node_id, "hospital", bundle)
                        token, callback = new_token, new_callback
                        continue
                    node_state["connection_state"] = body.get(
                        "connection_state", "ONLINE"
                    )
                    node_state["last_accepted_heartbeat"] = body.get(
                        "last_heartbeat_at"
                    )
                elif status == 403:
                    node_state["connection_state"] = "SUSPENDED"
                elif status == 401:
                    callback = None
                    if body.get("detail") == "CREDENTIAL_REVOKED":
                        node_state["connection_state"] = "CREDENTIAL_REVOKED"
                        print("CREDENTIAL_REVOKED", flush=True)
                        return 1
                    node_state["connection_state"] = "AUTHENTICATION_FAILED"
                else:
                    node_state["connection_state"] = "DEGRADED"
            except CredentialError:
                node_state["connection_state"] = "CREDENTIAL_RECOVERY_REQUIRED"
            except Exception:
                node_state["connection_state"] = "RECONNECTING"
                print(f"[{node_id}] Heartbeat interrupted", flush=True)
            shutdown_file = dirs["database"] / "shutdown.request"
            deadline_wait = time.monotonic() + heartbeat_interval_s
            while time.monotonic() < deadline_wait and not stop_event.is_set():
                if shutdown_file.exists():
                    try:
                        req = json.loads(shutdown_file.read_text(encoding="utf-8"))
                        if req.get("launch_id") == launch_id:
                            shutdown_file.unlink(missing_ok=True)
                            stop_event.set()
                            break
                    except Exception:
                        pass
                stop_event.wait(min(0.25, max(0.05, deadline_wait - time.monotonic())))

        print(f"[{node_id}] Graceful shutdown complete.", flush=True)
        return 0
    finally:
        http_server.shutdown()
        http_server.server_close()
        # Only remove PID/metadata files if they still belong to this exact launch_id.
        try:
            if meta_file.exists():
                current = json.loads(meta_file.read_text(encoding="utf-8"))
                if current.get("launch_id") == launch_id:
                    meta_file.unlink(missing_ok=True)
                    pid_file.unlink(missing_ok=True)
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run an independent BlockMed local research node."
    )
    parser.add_argument("--node-id", required=True)
    parser.add_argument("--site-name", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--storage-dir", required=True)
    parser.add_argument("--coordinator-url", default=DEFAULT_COORDINATOR_URL)
    parser.add_argument(
        "--provision",
        action="store_true",
        help="Read invitation from a private console prompt",
    )
    parser.add_argument("--heartbeat-interval", type=float, default=10.0)
    args = parser.parse_args()
    if args.provision:
        import getpass

        if not sys.stdin.isatty():
            parser.error("Provisioning requires an interactive terminal")
        invitation = getpass.getpass("One-time invitation: ").strip()
        if not invitation:
            parser.error("Invitation required")
        store = FederationCredentialStore(
            ensure_node_directories(Path(args.storage_dir))["database"]
        )
        store.save(args.node_id, "enrollment", invitation)
    return run_node(
        node_id=args.node_id,
        site_name=args.site_name,
        port=args.port,
        storage_dir=Path(args.storage_dir),
        coordinator_url=args.coordinator_url,
        heartbeat_interval_s=args.heartbeat_interval,
    )


if __name__ == "__main__":
    raise SystemExit(main())
