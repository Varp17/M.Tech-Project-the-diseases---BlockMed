"""Phase 8.1.2: Coordinator-to-node authenticated loopback HTTP client."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def _local_http():
    # Install only HTTP handlers. No system proxies, redirects or TLS initialization.
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    return opener


def query_node_health(
    *,
    expected_node_id: str,
    host: str,
    port: int,
    node_token: str,
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Query an approved loopback research node's /node/health endpoint and verify its identity."""
    if host not in ALLOWED_HOSTS:
        return {
            "reachable": False,
            "error": f"Refusing non-loopback host '{host}' in Phase 8.1.2 development mode",
            "latency_ms": 0.0,
        }
    url = f"http://{host}:{port}/node/health"
    req = urllib.request.Request(
        url, headers={"X-Node-Token": node_token}, method="GET"
    )
    t0 = time.perf_counter()
    try:
        with _local_http().open(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if body.get("node_id") != expected_node_id:
                return {
                    "reachable": False,
                    "error": "Node identity mismatch",
                    "latency_ms": latency_ms,
                }
            return {
                "reachable": True,
                "status_code": resp.status,
                "latency_ms": latency_ms,
                "node": body,
            }
    except urllib.error.HTTPError as exc:
        return {
            "reachable": False,
            "status_code": exc.code,
            "error": f"HTTP {exc.code}",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    except Exception as exc:
        return {
            "reachable": False,
            "error": type(exc).__name__,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
