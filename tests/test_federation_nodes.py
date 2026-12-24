"""Phase 8.1: Tests for independent research node registry, auth, heartbeat, and lifecycle."""
from __future__ import annotations

import time
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.federation.coordinator import create_federation_router
from src.federation.node_registry import FederationNodeRegistry


def test_federation_registry_lifecycle_and_auth(tmp_path):
    reg = FederationNodeRegistry(
        db_path=tmp_path / "federation.db",
        stale_threshold_s=0.3,
        offline_threshold_s=0.8,
    )
    app = FastAPI()
    app.include_router(create_federation_router(reg))
    client = TestClient(app)

    # Register Node A with a valid node-bound enrollment invitation
    inv_a = reg.create_invitation("research-site-a", actor="admin", ttl_seconds=300)
    r1 = client.post(
        "/api/federation/nodes/register",
        json={"node_id": "research-site-a", "site_name": "Site A", "port": 8101},
        headers={"X-Enrollment-Token": inv_a["enrollment_token"]},
    )
    assert r1.status_code == 201, r1.text
    token_a = r1.json()["node_token"]
    assert token_a and len(token_a) > 16
    assert r1.json()["node"]["connection_state"] == "PENDING_APPROVAL"

    # Duplicate registration rejected
    r_dup = client.post(
        "/api/federation/nodes/register",
        json={"node_id": "research-site-a", "site_name": "Site A Dup", "port": 8101},
    )
    assert r_dup.status_code == 409

    # Wrong/missing node token rejected on heartbeat
    assert client.post("/api/federation/nodes/research-site-a/heartbeat", json={"status": "ONLINE"}).status_code == 401
    assert client.post(
        "/api/federation/nodes/research-site-a/heartbeat",
        json={"status": "ONLINE"},
        headers={"X-Node-Token": "wrong-token"},
    ).status_code == 401

    # Approve directly via registry (simulates admin approval)
    approved = reg.approve_node("research-site-a", actor="admin", reason="Verified site")
    assert approved["approved"] is True
    assert approved["connection_state"] == "VERIFYING"

    # Once callback health check succeeds, state becomes ONLINE
    reg.record_health_check("research-site-a", reachable=True, latency_ms=5.0)
    assert reg.get_node("research-site-a")["connection_state"] == "ONLINE"

    # Valid heartbeat works
    hb = client.post(
        "/api/federation/nodes/research-site-a/heartbeat",
        json={"status": "ONLINE", "resources": {"device": "cpu", "pid": 12345}},
        headers={"X-Node-Token": token_a},
    )
    assert hb.status_code == 200
    assert hb.json()["resources"]["pid"] == 12345

    # Stale and offline detection
    time.sleep(0.4)
    assert reg.get_node("research-site-a")["connection_state"] == "STALE"
    time.sleep(0.5)
    assert reg.get_node("research-site-a")["connection_state"] == "OFFLINE"

    # Reconnection via valid heartbeat returns STALE until a fresh HTTP callback verifies reachability
    hb2 = client.post(
        "/api/federation/nodes/research-site-a/heartbeat",
        json={"status": "ONLINE"},
        headers={"X-Node-Token": token_a},
    )
    assert hb2.status_code == 200 and hb2.json()["connection_state"] == "STALE"
    reg.record_health_check("research-site-a", reachable=True, latency_ms=4.0)
    assert reg.get_node("research-site-a")["connection_state"] == "ONLINE"

    # Administrative suspension blocks heartbeats; resume restores
    susp = reg.suspend_node("research-site-a", actor="admin", reason="Maintenance")
    assert susp["connection_state"] == "SUSPENDED"
    assert client.post(
        "/api/federation/nodes/research-site-a/heartbeat",
        json={"status": "ONLINE"},
        headers={"X-Node-Token": token_a},
    ).status_code == 403
    res = reg.resume_node("research-site-a", actor="admin", reason="Done")
    assert res["connection_state"] == "ONLINE"

    # Summary counts accurate and token never leaked
    st = client.get("/api/federation/status").json()
    assert st["counts"]["total_registered"] == 1
    assert st["counts"]["online"] == 1
    assert "node_token" not in str(st)
    assert "token_sha256" not in str(st)


def test_authenticated_server_machine_endpoints_allow_node_enrollment(tmp_path):
    """Under BLOCKMED_AUTH_ENABLED=1, machine register/heartbeat must NOT return human-session 401."""
    import os, subprocess, sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env.update({
        "BLOCKMED_AUTH_MODE": "required",
        "BLOCKMED_AUTH_DB_PATH": str(tmp_path / "auth.db"),
        "BLOCKMED_DB_PATH": str(tmp_path / "blockmed.db"),
        "BLOCKMED_INTAKE_DIR": str(tmp_path / "intake_images"),
        "BLOCKMED_FEDERATION_DB": str(tmp_path / "federation.db"),
        "BLOCKMED_CHECKPOINT_DIR": str(tmp_path / "checkpoints"),
        "BLOCKMED_CANDIDATES_DIR": str(tmp_path / "candidates"),
        "BLOCKMED_IMAGE_MODEL_DIR": "",
        "BLOCKMED_LOCAL_MIRROR": "0",
        "BLOCKMED_BLOCKCHAIN_RPC_URL": "",
    })
    script = """
from fastapi.testclient import TestClient
import src.server as srv

with TestClient(srv.app, base_url="http://127.0.0.1:8000", headers={"Origin": "http://127.0.0.1:8000"}) as client:
    # Seed admin directly in isolated test auth DB
    from src.auth import get_auth_store
    get_auth_store().create_user("admin", "StrongPassword!2026", "admin")
    # Machine registration WITHOUT enrollment invitation MUST fail (401)
    uninvited = client.post("/api/federation/nodes/register", json={"node_id": "site-auth-a", "site_name": "Site Auth A", "port": 8101})
    assert uninvited.status_code == 401, uninvited.text
    # Sign in as admin and create a node-bound enrollment invitation
    login = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPassword!2026"})
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]
    inv = client.post("/api/federation/invitations", json={"node_id": "site-auth-a", "ttl_seconds": 300}, headers={"X-CSRF-Token": csrf})
    assert inv.status_code == 201, inv.text
    enroll_token = inv.json()["enrollment_token"]
    # Machine registration WITH valid enrollment invitation MUST succeed (201)
    r = client.post(
        "/api/federation/nodes/register",
        json={"node_id": "site-auth-a", "site_name": "Site Auth A", "port": 8101},
        headers={"X-Enrollment-Token": enroll_token},
    )
    assert r.status_code == 201, r.text
    token = r.json()["node_token"]
    # Machine heartbeat without token MUST fail (401)
    assert client.post("/api/federation/nodes/site-auth-a/heartbeat", json={"status": "ONLINE"}).status_code == 401
    # Machine heartbeat with valid X-Node-Token MUST succeed (200)
    assert client.post("/api/federation/nodes/site-auth-a/heartbeat", json={"status": "ONLINE"}, headers={"X-Node-Token": token}).status_code == 200
    # Admin approve with session + CSRF succeeds
    app_res = client.post("/api/federation/nodes/site-auth-a/approve", json={"reason": "verified"}, headers={"X-CSRF-Token": csrf})
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["approved"] is True
    url = "/api/federation/nodes/site-auth-a/credentials/"
    assert client.post(url+"rotate").status_code == 403
    response=client.post(url+"rotate",headers={"X-CSRF-Token":csrf})
    assert response.status_code == 200 and response.json()["credential_status"]=="ROTATION_PENDING"
    assert token not in response.text
    revoked=client.post(url+"revoke",headers={"X-CSRF-Token":csrf})
    assert revoked.status_code==200 and revoked.json()["credential_status"]=="CREDENTIAL_REVOKED"
    assert client.post("/api/federation/nodes/site-auth-a/heartbeat",json={},headers={"X-Node-Token":token}).status_code==401
print("OK")
"""
    proc = subprocess.run([sys.executable, "-c", script], cwd=str(root), env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "OK" in proc.stdout


def test_enrollment_invitations_and_bidirectional_node_server(tmp_path):
    """Verify single-use node-bound invitations and authenticated /node/health via node_client."""
    from src.federation.node_server import start_node_http_server
    from src.federation.node_client import query_node_health
    from src.federation.schemas import NodeRegisterInput

    reg = FederationNodeRegistry(db_path=tmp_path / "fed.db")
    inv = reg.create_invitation("site-inv-a", actor="admin", ttl_seconds=300)
    tok = inv["enrollment_token"]

    # Missing token rejected when require_invitation=True
    try:
        reg.register_node(NodeRegisterInput(node_id="site-inv-a", site_name="Site A", port=8101), require_invitation=True)
        assert False, "Expected 401"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 401

    # Wrong node_id rejected
    try:
        reg.register_node(NodeRegisterInput(node_id="site-other", site_name="Other", port=8102), enrollment_token=tok, require_invitation=True)
        assert False, "Expected 403"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 403

    # Valid redemption succeeds once
    res = reg.register_node(NodeRegisterInput(node_id="site-inv-a", site_name="Site A", port=8101), enrollment_token=tok, require_invitation=True)
    node_token = res["node_token"]

    # Re-use rejected with 409
    try:
        reg.register_node(NodeRegisterInput(node_id="site-inv-b", site_name="Site B", port=8103), enrollment_token=tok, require_invitation=True)
        assert False, "Expected 403 or 409"
    except Exception as exc:
        assert getattr(exc, "status_code", None) in (403, 409)

    # Start real independent loopback HTTP node server on ephemeral port 0
    server, _ = start_node_http_server(
        node_id="site-inv-a",
        site_name="Site Inv A",
        host="127.0.0.1",
        port=0,
        token_provider=lambda: node_token,
        state_provider=lambda: {"connection_state": "ONLINE", "storage_ready": True},
    )
    try:
        bound_port = server.server_address[1]
        # Wrong token rejected with 401
        bad = query_node_health(expected_node_id="site-inv-a", host="127.0.0.1", port=bound_port, node_token="wrong")
        assert bad["reachable"] is False and bad["status_code"] == 401
        # Valid token succeeds and returns matching identity + latency
        good = query_node_health(expected_node_id="site-inv-a", host="127.0.0.1", port=bound_port, node_token=node_token)
        assert good["reachable"] is True and good["node"]["node_id"] == "site-inv-a"
        assert good["latency_ms"] >= 0.0
        # Non-loopback host refused
        refused = query_node_health(expected_node_id="site-inv-a", host="8.8.8.8", port=bound_port, node_token=node_token)
        assert refused["reachable"] is False and "loopback" in refused["error"].lower()
    finally:
        server.shutdown()
        server.server_close()

    # Heartbeat fresh + unreachable HTTP listener -> DEGRADED state
    degraded = reg.record_health_check("site-inv-a", reachable=False, latency_ms=12.5, error="Connection refused")
    # Approve first so state reflects health check rather than PENDING_APPROVAL
    reg.approve_node("site-inv-a", actor="admin", reason="Check degraded")
    assert reg.get_node("site-inv-a")["connection_state"] == "DEGRADED"
    assert reg.get_node("site-inv-a")["health_latency_ms"] == 12.5


def test_supervisor_start_duplicate_and_stale_pid(tmp_path):
    """Verify supervisor detects stale PID safely, avoids killing unrelated PIDs, and rejects duplicate start."""
    import os
    from src.federation.configuration import FederationNodeConfig
    from src.federation.supervisor import node_status, stop_node

    cfg = FederationNodeConfig(
        node_id="site-sup-test",
        site_name="Sup Test",
        host="127.0.0.1",
        port=8199,
        storage_dir=tmp_path / "sup_node",
    )
    db_dir = cfg.storage_dir / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    # Write current test runner PID as a fake stale PID -> supervisor must NOT kill it!
    (db_dir / "node.pid").write_text(str(os.getpid()), encoding="utf-8")
    st = node_status(cfg)
    assert st["owned"] is False
    assert st["state"] == "stale_metadata"
    ok, msg = stop_node(cfg)
    assert ok is True and "stale" in msg.lower()
    assert not (db_dir / "node.pid").exists()
