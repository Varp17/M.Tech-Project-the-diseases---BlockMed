"""
Unit and integration tests for security hardening, Pydantic validation boundaries,
CORS policy, and thread-safe simulation locks.
"""

import pytest
import math
import threading
from fastapi.testclient import TestClient
from src.server import app, simulation_lock

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c

def test_predict_nan_inf_rejected(client):
    """Ensure non-finite floats, nulls, and malformed vector items are blocked with HTTP 400."""
    # Test null value in vector
    null_vector = [0.1] * 63 + [None]
    res_null = client.post("/api/predict", json={"features": null_vector})
    assert res_null.status_code == 400

    # Test string value in float vector
    str_vector = [0.1] * 63 + ["malicious_str"]
    res_str = client.post("/api/predict", json={"features": str_vector})
    assert res_str.status_code == 400

    # Test raw unquoted NaN JSON payload if parsed
    raw_nan = '{"features": [' + ','.join(['0.1'] * 63) + ', NaN]}'
    res_raw = client.post("/api/predict", content=raw_nan, headers={"Content-Type": "application/json"})
    assert res_raw.status_code == 400

def test_predict_dimension_boundary(client):
    """Ensure vectors with anything other than 64 dimensions are strictly rejected."""
    short_vec = [0.5] * 63
    res_short = client.post("/api/predict", json={"features": short_vec})
    assert res_short.status_code == 400

    long_vec = [0.5] * 65
    res_long = client.post("/api/predict", json={"features": long_vec})
    assert res_long.status_code == 400

def test_daemon_interval_bounds(client):
    """Ensure daemon interval respects minimum (5s) and maximum (86400s) bounds."""
    # Under minimum (e.g. 2s)
    res_too_low = client.post("/api/daemon/start", json={"interval_seconds": 2})
    assert res_too_low.status_code == 400

    # Negative interval
    res_neg = client.post("/api/daemon/start", json={"interval_seconds": -60})
    assert res_neg.status_code == 400

    # Over maximum (>86400s)
    res_too_high = client.post("/api/daemon/start", json={"interval_seconds": 100000})
    assert res_too_high.status_code == 400

    # Valid interval (e.g. 60s)
    res_valid = client.post("/api/daemon/start", json={"interval_seconds": 60})
    assert res_valid.status_code == 200
    assert res_valid.json()["status"] == "STARTED"

    # Stop daemon
    client.post("/api/daemon/stop")

def test_cors_security_headers(client):
    """Verify CORS headers respond correctly to allowed local dev origin."""
    headers = {
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
    }
    res = client.options("/api/status", headers=headers)
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert res.headers.get("access-control-allow-credentials") == "true"

def test_simulation_lock_thread_safety():
    """A concurrent thread cannot observe model state during a mutation."""
    outcomes = []
    def try_lock():
        acquired = simulation_lock.acquire(timeout=0.05)
        outcomes.append(acquired)
        if acquired:
            simulation_lock.release()
    with simulation_lock:
        worker = threading.Thread(target=try_lock)
        worker.start()
        worker.join(timeout=1)
    assert outcomes == [False]
    worker = threading.Thread(target=try_lock)
    worker.start()
    worker.join(timeout=1)
    assert outcomes == [False, True]
