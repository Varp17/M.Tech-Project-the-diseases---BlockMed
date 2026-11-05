"""
Live HTTP integration test verifying the active server on port 8000.
Tests:
1. Static HTML and bundled JavaScript/CSS asset delivery (HTTP 200)
2. Live status and real-time telemetry
3. Multi-modal clinical predictions across 4 Indian modalities
4. Byzantine attack injection and autonomous state rollback
5. Checkpoint certification and DAG rollback recovery
6. Quarantined center verification and 120 ETH stake slashing
7. 24/7 background continuous training daemon start/stop lifecycle
"""

import re
import socket
import httpx
import pytest
from fastapi.testclient import TestClient
from src.server import app

BASE_URL = "http://127.0.0.1:8000"

def is_live_server_running(host="127.0.0.1", port=8000) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except (OSError, ConnectionRefusedError):
        return False

def get_client(timeout=15.0):
    if is_live_server_running():
        return httpx.Client(base_url=BASE_URL, timeout=timeout)
    else:
        return TestClient(app)

def test_live_frontend_serving():
    client = get_client(timeout=10.0)

    # 1. Test HTML document
    res_html = client.get("/")
    assert res_html.status_code == 200
    assert "Self-Healing Blockchain-Orchestrated Federated Oncology" in res_html.text or "root" in res_html.text

    # 2. Extract and test JS/CSS bundle assets
    assets = re.findall(r'/assets/[a-zA-Z0-9_\-\.]+\.(?:js|css)', res_html.text)
    assert len(assets) >= 2, f"Expected JS and CSS bundles, got {assets}"

    for asset_path in assets:
        res_asset = client.get(asset_path)
        assert res_asset.status_code == 200, f"Asset {asset_path} failed with {res_asset.status_code}"
        assert len(res_asset.content) > 500, f"Asset {asset_path} unexpectedly small ({len(res_asset.content)} bytes)"

def test_live_simulation_and_rollback_flow():
    client = get_client()

    # Reset to known genesis state
    res_reset = client.post("/api/reset")
    assert res_reset.status_code == 200

    # Step 1: Honest Federated Round
    res_honest = client.post("/api/simulate-step", json={"inject_attack": False})
    assert res_honest.status_code == 200
    data_h = res_honest.json()
    assert data_h["rollback_executed"] is False
    assert data_h["latest_event"]["type"] == "CERTIFIED"

    # Step 2: Injected Byzantine Attack Round
    res_attack = client.post("/api/simulate-step", json={
        "inject_attack": True,
        "attack_type": "stealth_evasion"
    })
    assert res_attack.status_code == 200
    data_a = res_attack.json()
    assert data_a["rollback_executed"] is True
    assert data_a["latest_event"]["type"] == "ROLLBACK"
    assert data_a["cumulative_slashed_eth"] == 120.0
    assert len(data_a["quarantined_hospitals"]) == 3

    # Verify hospital list reflects quarantined status
    hospitals = client.get("/api/hospitals").json()["hospitals"]
    quarantined = [h for h in hospitals if h["is_quarantined"]]
    assert len(quarantined) == 3
    quar_ids = [h["id"] for h in quarantined]
    assert quar_ids == [0, 1, 2]

def test_live_multi_modal_clinical_inference():
    client = get_client()

    samples_data = client.get("/api/samples").json()
    samples = samples_data["samples"]
    assert len(samples) >= 8

    modalities_tested = set()
    for s in samples:
        mod = s["modality"]
        modalities_tested.add(mod)

        res_pred = client.post("/api/predict", json={
            "features": s["features"],
            "modality": mod
        })
        assert res_pred.status_code == 200
        pred = res_pred.json()
        assert pred["modality"] == mod
        assert "prediction" in pred
        assert "confidence_percent" in pred
        assert "risk_tier" in pred
        assert "clinical_recommendation" in pred
        assert "student_study_notes" in pred
        assert len(pred["similar_historical_cases"]) >= 1
        assert pred["grad_cam_heatmap_b64"].startswith("data:image/png;base64,")

    assert {"oncology", "pulmonary", "dermatology", "cardiometabolic"}.issubset(modalities_tested)

def test_live_daemon_controls():
    client = get_client()

    # Start daemon
    r_start = client.post("/api/daemon/start", json={"interval_seconds": 3600})
    assert r_start.status_code == 200

    r_stat = client.get("/api/daemon/status")
    assert r_stat.status_code == 200
    assert r_stat.json()["daemon_active"] is True

    # Stop daemon
    r_stop = client.post("/api/daemon/stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["status"] == "STOPPED"

def test_live_predict_image_upload():
    import io
    from PIL import Image

    client = get_client()

    # Create synthetic test biopsy image
    img = Image.new("RGB", (300, 300), color=(180, 50, 120))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)

    files = {"file": ("patient_slide_biopsy.jpg", buf.read(), "image/jpeg")}
    data = {"modality": "oncology"}

    res = client.post("/api/predict-image", files=files, data=data)
    assert res.status_code == 200
    res_data = res.json()
    assert res_data["modality"] == "oncology"
    assert "prediction" in res_data
    assert "confidence_percent" in res_data
    assert res_data["grad_cam_heatmap_b64"].startswith("data:image/png;base64,")
    assert res_data["image_metadata"]["exif_scrubbed"] is True
    assert len(res_data["features"]) == 64

def test_live_crm_patients_and_network_topology():
    client = get_client()

    # Test CRM patients
    r_crm = client.get("/api/crm/patients")
    assert r_crm.status_code == 200
    crm_data = r_crm.json()
    assert crm_data["total"] >= 4
    for pt in crm_data["patients"]:
        assert "@abdm" in pt["abha_id"]
        assert pt["consent_artifact"]["status"] == "ACTIVE_GRANTED"

    # Test network topology
    r_topo = client.get("/api/network/topology")
    assert r_topo.status_code == 200
    topo_data = r_topo.json()
    assert topo_data["total_nodes"] == 10
    assert len(topo_data["rbac_matrix"]) >= 4


