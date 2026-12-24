"""Single-account Windows integration with real DPAPI, using only temporary data."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, HTTPException

from src.federation import credential_store as cs
from src.federation.coordinator import create_federation_router
from src.federation.health_monitor import FederationHealthMonitor
from src.federation.node_registry import FederationNodeRegistry
from src.federation.schemas import NodeHeartbeatInput, NodeRegisterInput


def setup_site(reg, node="site-one"):
    invitation = reg.create_invitation(node, actor="admin")
    result = reg.register_node(
        NodeRegisterInput(node_id=node, site_name="Site", port=8101),
        enrollment_token=invitation["enrollment_token"],
        require_invitation=True,
    )
    reg.approve_node(node, actor="admin")
    return result


def test_windows_store(tmp_path, monkeypatch):
    store = cs.FederationCredentialStore(tmp_path)
    assert store.verify_storage_available()
    node = "site-one"
    value = secrets.token_urlsafe()
    assert store.load(node, "hospital") is None
    store.save(node, "hospital", value)
    path = store.path(node, "hospital")
    assert value.encode() not in path.read_bytes()
    assert value not in str(store.metadata(node, "hospital"))
    for name, purpose in [(node, "enrollment"), ("site-two", "hospital")]:
        shutil.copyfile(path, store.path(name, purpose))
        with pytest.raises(cs.CredentialError):
            store.load(name, purpose)

    def fail(*args):
        raise OSError()

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(cs.CredentialError):
        store.save(node, "hospital", "replacement")
    assert store.load(node, "hospital") == value
    path.write_bytes(b"corrupt")
    with pytest.raises(cs.CredentialError):
        store.load(node, "hospital")


def test_unavailable(tmp_path, monkeypatch):
    def fail(*a, **kw):
        raise cs.CredentialError("CREDENTIAL_STORAGE_UNAVAILABLE")

    monkeypatch.setattr(cs, "_dpapi", fail)
    with pytest.raises(cs.CredentialError):
        cs.FederationCredentialStore(tmp_path).save("site-one", "hospital", "example")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("purpose", ["hospital", "callback"])
def test_migration(tmp_path, purpose, monkeypatch):
    store = cs.FederationCredentialStore(tmp_path)
    token = secrets.token_urlsafe()
    if purpose == "callback":
        purpose += "-" + cs.digest(token)
    old = tmp_path / "old.json"
    old.write_text(json.dumps(dict(node_id="site-one", node_token=token)))

    def migrate(valid=True):
        return store.migrate("site-one", purpose, old, lambda v: valid and v == token)

    with pytest.raises(cs.CredentialError):
        migrate(False)
    assert old.exists()
    with monkeypatch.context() as m:

        def fail(*args):
            raise OSError()

        m.setattr(os, "replace", fail)
        with pytest.raises(cs.CredentialError):
            migrate()
    assert old.exists()
    assert migrate() == migrate() == token
    assert not old.exists()


def test_rotation_restarts_revocation_and_reenrollment(tmp_path):
    reg = FederationNodeRegistry(tmp_path / "fed.db")
    site = "site-one"
    result = setup_site(reg)
    old = result["node_token"]
    cb = result["callback_token"]
    assert old != cb

    def hb(t):
        return reg.record_heartbeat(site, NodeHeartbeatInput(), token=t)

    reg.suspend_node(site, actor="admin")
    with pytest.raises(HTTPException):
        reg.change_credential(site, "rotate", "admin")
    reg.resume_node(site, actor="admin")
    reg.change_credential(site, "rotate", "admin")
    offer = hb(old)["rotation_offer"]
    reg = FederationNodeRegistry(reg.db_path)
    assert hb(old)["rotation_offer"] == offer
    store = cs.FederationCredentialStore(tmp_path / "hospital")
    new, new_cb = json.loads(store.rotation_bundle(site, offer))
    assert hb(new)["credential_version"] == 2
    with pytest.raises(HTTPException):
        hb(old)
    monitor = FederationHealthMonitor(reg)
    assert monitor._callback_tokens[site] == new_cb
    public = str([reg.list_events(), reg.list_nodes(), monitor.status()])
    for secret in [old, cb, new, new_cb]:
        assert secret not in public
        assert secret.encode() not in reg.db_path.read_bytes()
    reg.change_credential(site, "revoke", "admin")
    reg = FederationNodeRegistry(reg.db_path)
    assert not FederationHealthMonitor(reg).status()["callback_tokens_loaded"]
    with pytest.raises(HTTPException):
        hb(new)
    with pytest.raises(HTTPException):
        reg.resume_node(site, actor="admin")
    with pytest.raises(HTTPException):
        reg.register_node(NodeRegisterInput(node_id=site, site_name="Site", port=8101))
    assert setup_site(reg)["node"]["approved"] is False
    with pytest.raises(HTTPException):
        hb(new)


def test_isolated_missing_and_corrupt(tmp_path):
    reg = FederationNodeRegistry(tmp_path / "fed.db")
    for node in ["site-one", "site-two", "site-three"]:
        setup_site(reg, node)
    first = reg.credential_info("site-one")
    second = reg.credential_info("site-two")
    assert first and second
    reg.store.delete("site-one", "callback-" + first)
    monitor = FederationHealthMonitor(reg)
    assert monitor.status()["callback_tokens_loaded"] == 2
    assert monitor.status()["credentials_missing"] == 1
    reg.store.path("site-two", "callback-" + second).write_bytes(b"garbage")
    monitor.refresh()
    assert monitor.status()["callback_tokens_loaded"] == 1
    assert monitor.status()["credential_recovery_failures"] == 2


def wait_until(predicate):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    pytest.fail("Node did not reach required state")


def test_node_subprocess_restart_and_rotation(tmp_path):
    reg = FederationNodeRegistry(tmp_path / "fed.db")
    app = FastAPI()
    app.include_router(create_federation_router(reg))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        svc = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        worker = threading.Thread(
            target=svc.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        try:
            wait_until(lambda: svc.started)
            node = "site-one"
            directory = tmp_path / "hospital"
            store = cs.FederationCredentialStore(directory / "database")
            store.save(
                node,
                "enrollment",
                reg.create_invitation(node, actor="admin")["enrollment_token"],
            )
            with socket.socket() as reserve:
                reserve.bind(("127.0.0.1", 0))
                node_port = reserve.getsockname()[1]
            for launch in range(2):
                prev = reg.get_node(node)["last_heartbeat_at"] if launch else None
                proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "src.federation.node",
                        "--node-id",
                        node,
                        "--site-name",
                        "Site One",
                        "--port",
                        str(node_port),
                        "--storage-dir",
                        str(directory),
                        "--heartbeat-interval",
                        "0.3",
                        "--coordinator-url",
                        f"http://127.0.0.1:{port}",
                    ]
                )
                try:
                    wait_until(
                        lambda: (
                            reg.list_nodes()
                            and reg.get_node(node)["last_heartbeat_at"] != prev
                        )
                    )
                    if not launch:
                        reg.approve_node(node, actor="admin")
                        reg.change_credential(node, "rotate", "admin")
                        wait_until(
                            lambda: reg.get_node(node)["credential_version"] == 2
                        )
                    assert store.load(node, "enrollment") is None
                    assert store.load(node, "hospital")
                    assert FederationHealthMonitor(reg).run_once()["healthy_nodes"] == 1
                    assert proc.poll() is None
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                    proc.wait(timeout=10)
        finally:
            svc.should_exit = True
            worker.join(5)


def test_registry_legacy_migration_and_fresh_process(tmp_path):
    reg = FederationNodeRegistry(tmp_path / "fed.db")
    result = setup_site(reg)
    node = "site-one"
    # Model the earlier one-token schema using only this synthetic fixture.
    with reg.connect() as conn:
        conn.execute(
            "UPDATE federation_nodes SET callback_hash=NULL WHERE node_id=?", (node,)
        )
    legacy = reg.store.root / "site-one.json"
    legacy.write_text(json.dumps(dict(node_id=node, node_token=result["node_token"])))
    probe = """
import sys
from src.federation.node_registry import FederationNodeRegistry
from src.federation.health_monitor import FederationHealthMonitor
r=FederationNodeRegistry(sys.argv[1])
assert FederationHealthMonitor(r).status()['callback_tokens_loaded']==1
"""
    for _ in range(2):
        subprocess.run(
            [sys.executable, "-c", probe, str(reg.db_path)], check=True, timeout=15
        )
        assert not legacy.exists()
    assert result["node_token"].encode() not in b"".join(
        p.read_bytes() for p in reg.store.root.glob("*.dpapi")
    )
