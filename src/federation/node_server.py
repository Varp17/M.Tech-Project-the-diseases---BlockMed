"""Phase 8.1.2: Lightweight authenticated HTTP listening server for a local research node."""
from __future__ import annotations

import hmac
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from src.federation.configuration import SOFTWARE_VERSION


def start_node_http_server(
    *,
    node_id: str,
    site_name: str,
    host: str,
    port: int,
    token_provider: Callable[[], Optional[str]],
    state_provider: Callable[[], dict[str, Any]],
    supported_tasks: Optional[list[str]] = None,
) -> tuple[ThreadingHTTPServer, threading.Thread]:
    """Start a lightweight loopback HTTP server exposing /node/health, /status, /capabilities, /version."""
    started_at = time.monotonic()
    tasks = list(supported_tasks or ["pneumonia"])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _check_auth(self) -> bool:
            expected = token_provider()
            provided = self.headers.get("X-Node-Token", "")
            if not expected or not provided:
                return False
            return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_auth():
                self._send_json(401, {"detail": "Invalid or missing node token"})
                return
            path = self.path.split("?", 1)[0]
            st = state_provider()
            base = {
                "node_id": node_id,
                "site_name": site_name,
                "pid": os.getpid(),
                "host": host,
                "port": self.connection.getsockname()[1],
                "software_version": SOFTWARE_VERSION,
                "uptime_s": round(time.monotonic() - started_at, 2),
                "connection_state": st.get("connection_state", "UNKNOWN"),
                "last_accepted_heartbeat": st.get("last_accepted_heartbeat"),
                "supported_tasks": tasks,
                "device": "cpu",
                "storage_ready": bool(st.get("storage_ready", True)),
            }
            if path in ("/node/health", "/node/status"):
                self._send_json(200, base)
            elif path == "/node/capabilities":
                self._send_json(200, {"node_id": node_id, "supported_tasks": tasks, "device": "cpu"})
            elif path == "/node/version":
                self._send_json(200, {"node_id": node_id, "software_version": SOFTWARE_VERSION})
            else:
                self._send_json(404, {"detail": "Not found"})

    server = ThreadingHTTPServer((host, port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name=f"node-http-{node_id}")
    thread.start()
    return server, thread
