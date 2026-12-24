"""Phase 8.1.3B.2: Live 3-hospital runtime acceptance script against real src.server:app."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS_DIR = ROOT / "artifacts" / "verification"


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bm_fed_live_", ignore_cleanup_errors=True) as tmp:
        tp = Path(tmp)
        env = os.environ.copy()
        env.update({
            "BLOCKMED_AUTH_MODE": "required",
            "BLOCKMED_AUTH_DB_PATH": str(tp / "auth.db"),
            "BLOCKMED_DB_PATH": str(tp / "blockmed.db"),
            "BLOCKMED_INTAKE_DIR": str(tp / "intake"),
            "BLOCKMED_FEDERATION_DB": str(tp / "coordinator" / "federation.db"),
            "BLOCKMED_CHECKPOINT_DIR": str(tp / "checkpoints"),
            "BLOCKMED_CANDIDATES_DIR": str(tp / "candidates"),
            "BLOCKMED_IMAGE_MODEL_DIR": "",
            "BLOCKMED_LOCAL_MIRROR": "0",
            "BLOCKMED_BLOCKCHAIN_RPC_URL": "",
        })

        script = """
import json, time
from fastapi.testclient import TestClient
from src.auth import get_auth_store
from src.federation.health_monitor import get_federation_health_monitor
from src.federation.node_server import start_node_http_server
import src.server as srv

get_auth_store().create_user("admin", "StrongPassword!2026", "admin")
servers = []
tokens = {}
try:
    with TestClient(srv.app, base_url="http://127.0.0.1:8000", headers={"Origin": "http://127.0.0.1:8000"}) as client:
        login = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPassword!2026"})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]

        for nid, name in (("site-a", "Hospital A"), ("site-b", "Hospital B"), ("site-c", "Hospital C")):
            srv_http, _ = start_node_http_server(
                node_id=nid, site_name=name, host="127.0.0.1", port=0,
                token_provider=lambda n=nid: tokens.get(n),
                state_provider=lambda: {"connection_state": "ONLINE", "storage_ready": True},
            )
            servers.append((nid, srv_http))
            port = srv_http.server_address[1]
            inv = client.post("/api/federation/invitations", json={"node_id": nid, "ttl_seconds": 300}, headers={"X-CSRF-Token": csrf})
            assert inv.status_code == 201, inv.text
            reg = client.post(
                "/api/federation/nodes/register",
                json={"node_id": nid, "site_name": name, "port": port},
                headers={"X-Enrollment-Token": inv.json()["enrollment_token"]},
            )
            assert reg.status_code == 201, reg.text
            tokens[nid] = reg.json()["callback_token"]
            app = client.post(f"/api/federation/nodes/{nid}/approve", json={"reason": "live acceptance"}, headers={"X-CSRF-Token": csrf})
            assert app.status_code == 200, app.text

        hm = get_federation_health_monitor()
        hm.run_once()
        st = client.get("/api/federation/status").json()
        assert st["counts"]["online"] == 3, st

        # Simulate coordinator restart with a fresh FederationHealthMonitor on the same DB
        from src.federation.health_monitor import FederationHealthMonitor
        from src.federation.node_registry import get_federation_registry
        fresh = FederationHealthMonitor(get_federation_registry(), poll_interval_s=10.0, request_timeout_s=2.0)
        assert fresh.status()["callback_tokens_loaded"] == 3
        res = fresh.run_once()
        assert res["healthy_nodes"] == 3, res
        print(json.dumps({
            "passed": True,
            "online_before_restart": st["counts"]["online"],
            "tokens_recovered_after_restart": fresh.status()["callback_tokens_loaded"],
            "healthy_after_restart": res["healthy_nodes"],
            "avg_latency_ms": res["avg_latency_ms"],
        }))
finally:
    for _, s in servers:
        s.shutdown()
        s.server_close()
"""
        proc = subprocess.run([sys.executable, "-c", script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)
        out = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "exit_code": proc.returncode,
            "result": json.loads(proc.stdout.strip().splitlines()[-1]) if proc.returncode == 0 else None,
            "stderr_tail": proc.stderr[-800:] if proc.returncode != 0 else "",
        }
        (RESULTS_DIR / "federation_runtime_results.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(out, indent=2))
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
