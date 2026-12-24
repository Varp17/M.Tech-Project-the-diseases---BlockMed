"""Phase 8.1.3B.1: Tests for automatic FederationHealthMonitor bidirectional callbacks."""
from __future__ import annotations

import time

from src.federation.health_monitor import FederationHealthMonitor
from src.federation.node_registry import FederationNodeRegistry
from src.federation.node_server import start_node_http_server
from src.federation.schemas import NodeRegisterInput


def test_health_monitor_automatic_polling_degraded_and_recovery(tmp_path):
    """Verify FederationHealthMonitor calls query_node_health() + record_health_check() autonomously."""
    reg = FederationNodeRegistry(db_path=tmp_path / "fed.db", stale_threshold_s=10.0, offline_threshold_s=30.0)
    monitor = FederationHealthMonitor(reg, poll_interval_s=0.25, request_timeout_s=1.0)

    # Start real loopback node HTTP listener on ephemeral port
    token_holder = {"token": None}
    server, _ = start_node_http_server(
        node_id="site-hm-a",
        site_name="Site HM A",
        host="127.0.0.1",
        port=0,
        token_provider=lambda: token_holder["token"],
        state_provider=lambda: {"connection_state": "ONLINE", "storage_ready": True},
    )
    try:
        port = server.server_address[1]
        inv = reg.create_invitation("site-hm-a", actor="admin", ttl_seconds=300)
        res = reg.register_node(
            NodeRegisterInput(node_id="site-hm-a", site_name="Site HM A", port=port),
            enrollment_token=inv["enrollment_token"],
            require_invitation=True,
        )
        token_holder["token"] = res["callback_token"]
        monitor.register_callback_token("site-hm-a", res["callback_token"])
        reg.approve_node("site-hm-a", actor="admin", reason="Approved for health monitor test")

        # Start monitor (and verify duplicate start is a no-op)
        monitor.start()
        t1 = monitor._thread
        monitor.start()
        assert monitor._thread is t1
        assert monitor.status()["worker_running"] is True

        # Wait for autonomous poll to verify HTTP callback -> ONLINE with measured latency
        for _ in range(20):
            node = reg.get_node("site-hm-a")
            if node.get("health_reachable") is True:
                break
            time.sleep(0.1)
        node = reg.get_node("site-hm-a")
        assert node["health_reachable"] is True
        assert node["connection_state"] == "ONLINE"
        assert node["health_latency_ms"] is not None and node["health_latency_ms"] >= 0.0
        assert monitor.status()["total_cycles"] >= 1
        assert monitor.status()["healthy_nodes"] == 1
    finally:
        server.shutdown()
        server.server_close()

    # Now listener is stopped while heartbeat is still fresh -> monitor MUST detect DEGRADED automatically
    for _ in range(25):
        if reg.get_node("site-hm-a")["connection_state"] == "DEGRADED":
            break
        time.sleep(0.1)
    assert reg.get_node("site-hm-a")["connection_state"] == "DEGRADED"
    assert reg.get_node("site-hm-a")["health_reachable"] is False

    # Wrong token -> auth failure counted cleanly
    original = token_holder["token"]
    token_holder["token"] = "bad-token"
    server2, _ = start_node_http_server(
        node_id="site-hm-a",
        site_name="Site HM A",
        host="127.0.0.1",
        port=port,
        token_provider=lambda: token_holder["token"],
        state_provider=lambda: {"connection_state": "ONLINE", "storage_ready": True},
    )
    try:
        s_bad = monitor.run_once()
        assert s_bad["auth_failures"] == 1
        assert s_bad["healthy_nodes"] == 0

        # Restore correct token -> automatic recovery to ONLINE
        token_holder["token"] = original
        assert token_holder["token"] is not None
        monitor.register_callback_token("site-hm-a", token_holder["token"])
        s_ok = monitor.run_once()
        assert s_ok["healthy_nodes"] == 1
        assert s_ok["auth_failures"] == 0
        assert reg.get_node("site-hm-a")["connection_state"] == "ONLINE"

        # Stop original monitor and create a FRESH monitor on the existing DB
        # WITHOUT calling register_callback_token() -> must recover automatically!
        monitor.stop()
        fresh_monitor = FederationHealthMonitor(reg, poll_interval_s=0.25, request_timeout_s=1.0)
        assert fresh_monitor.status()["callback_tokens_loaded"] == 1
        s_fresh = fresh_monitor.run_once()
        assert s_fresh["healthy_nodes"] == 1
        assert s_fresh["auth_failures"] == 0
        assert reg.get_node("site-hm-a")["connection_state"] == "ONLINE"
    finally:
        monitor.stop()
        assert monitor.status()["worker_running"] is False
        server2.shutdown()
        server2.server_close()
