"""
Integration tests for FastAPI REST API endpoints using TestClient.
Tests all endpoints, simulation rollback lifecycle, daemon controls, and error states.
"""

import pytest
from fastapi.testclient import TestClient
from src.server import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c

def test_api_status(client):
    res = client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "OPERATIONAL"
    assert "diagnostic_accuracy_percent" in data
    assert "f1_score" in data
    assert "active_hospitals" in data
    assert data["total_hospitals"] == 10
    assert "daemon" in data

def test_api_samples(client):
    res = client.get("/api/samples")
    assert res.status_code == 200
    data = res.json()
    samples = data.get("samples", [])
    assert len(samples) >= 8
    modalities = {s["modality"] for s in samples}
    assert "oncology" in modalities
    assert "pulmonary" in modalities
    assert "dermatology" in modalities

def test_api_hospitals(client):
    res = client.get("/api/hospitals")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 10
    assert len(data["hospitals"]) == 10
    # First 3 centers are configured byzantine
    assert data["hospitals"][0]["is_byzantine"] is True
    assert data["hospitals"][6]["role"] == "Validator Committee"

def test_api_predict_valid(client):
    samples = client.get("/api/samples").json()["samples"]
    sample = samples[0]

    res = client.post("/api/predict", json={
        "features": sample["features"],
        "modality": sample["modality"]
    })
    assert res.status_code == 200
    data = res.json()
    assert "prediction" in data
    assert "grad_cam_heatmap_b64" in data
    assert data["grad_cam_heatmap_b64"] is None
    assert data["clinical_use"] is False
    assert len(data["similar_historical_cases"]) >= 1

def test_api_predict_invalid_dimensions(client):
    res = client.post("/api/predict", json={"features": [1.0, 2.0, 3.0]})
    assert res.status_code == 400

def test_api_similar_cases_endpoint(client):
    samples = client.get("/api/samples").json()["samples"]
    sample = samples[0]

    # 1. Valid request
    res = client.post("/api/similar-cases", json={
        "features": sample["features"],
        "modality": sample["modality"],
        "top_k": 3
    })
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["matched_cases_count"] <= 3
    assert len(data["similar_cases"]) > 0
    case0 = data["similar_cases"][0]
    assert "case_id" in case0
    assert "similarity_score_percent" in case0
    assert "historical_diagnosis" in case0
    assert "treatment_administered" in case0

    # 2. Invalid dimensions
    res_err = client.post("/api/similar-cases", json={
        "features": [0.1, 0.2],
        "modality": "oncology"
    })
    assert res_err.status_code == 400

def test_api_simulate_honest_and_attack_rollback(client):
    # 1. Honest step
    res_honest = client.post("/api/simulate-step", json={"inject_attack": False})
    assert res_honest.status_code == 200
    data_h = res_honest.json()
    assert data_h["rollback_executed"] is False
    assert data_h["latest_event"]["type"] == "CERTIFIED"

    # 2. Attack step
    res_attack = client.post("/api/simulate-step", json={
        "inject_attack": True,
        "attack_type": "stealth_evasion"
    })
    assert res_attack.status_code == 200
    data_a = res_attack.json()
    assert 0 <= data_a["candidate_validation_accuracy"] <= 1
    assert len(data_a["trust_scores"]) == 10
    assert data_a["latest_event"]["type"] == ("ROLLBACK" if data_a["rollback_executed"] else "CERTIFIED")

def test_api_unsupervised_clusters(client):
    res = client.get("/api/unsupervised/clusters")
    assert res.status_code == 200
    data = res.json()
    assert data["n_clusters"] == 4
    assert "phenotype_catalog" in data

def test_api_daemon_lifecycle(client):
    # Start daemon
    res_start = client.post("/api/daemon/start", json={"interval_seconds": 3600})
    assert res_start.status_code == 200

    # Check status
    res_status = client.get("/api/daemon/status")
    assert res_status.status_code == 200
    assert res_status.json()["daemon_active"] is True

    # Stop daemon
    res_stop = client.post("/api/daemon/stop")
    assert res_stop.status_code == 200
    assert res_stop.json()["status"] == "STOPPED"

def test_api_audit_export(client):
    res = client.get("/api/audit-export")
    assert res.status_code == 200
    data = res.json()
    assert "certified_checkpoints" in data
    assert "event_ledger" in data

def test_api_predict_uploaded_image(client):
    import io
    from PIL import Image
    # Create synthetic test image
    img = Image.new("RGB", (180, 180), color=(180, 60, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)

    files = {"file": ("test_slide.jpg", buf, "image/jpeg")}
    data = {"modality": "oncology"}
    res = client.post("/api/predict-image", files=files, data=data)
    assert res.status_code == 200
    pred = res.json()
    assert "prediction" in pred
    assert "confidence_percent" in pred
    assert pred["grad_cam_heatmap_b64"] is None
    assert pred["abstained"] is True
    assert pred["confidence_percent"] is None
    assert len(pred["image_metadata"]["sha256"]) == 64
    assert "image_metadata" in pred
    assert pred["image_metadata"]["exif_stripped"] is True

def test_api_crm_patients(client):
    res = client.get("/api/crm/patients")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] >= 4
    for p in data["patients"]:
        assert "abha_id" in p
        assert "consent_artifact" in p
        assert p["consent_artifact"]["status"] == "SIMULATED_ONLY"
        assert p["synthetic"] is True
        assert p["consent_artifact"]["standards_compliance"] == []
        assert len(p["timeline"]) >= 1

def test_api_network_topology(client):
    res = client.get("/api/network/topology")
    assert res.status_code == 200
    data = res.json()
    assert data["total_nodes"] == 10
    assert len(data["rbac_matrix"]) >= 4
    for node in data["nodes"]:
        assert "node_id" in node
        assert "mtls_status" in node
        assert "ip_address" in node

def test_api_diseases(client):
    res = client.get("/api/diseases")
    assert res.status_code == 200
    data = res.json()
    assert data["total_diseases"] == 4
    expected_keys = {"breast_cancer", "tuberculosis", "pneumonia", "melanoma"}
    assert set(data["catalog"].keys()) == expected_keys
    for d in data["disease_list"]:
        assert "icd_11" in d
        assert "benchmark" in d
        assert "scanner_specs" in d

def test_api_classify_document_type(client):
    import io
    from PIL import Image

    # 1. Grayscale X-ray image (Type B)
    gray_img = Image.new("L", (100, 100), color=128)
    buf = io.BytesIO()
    gray_img.save(buf, format="JPEG")
    buf.seek(0)
    res_b = client.post("/api/classify-document-type", files={"file": ("cxr.jpg", buf, "image/jpeg")})
    assert res_b.status_code == 200
    data_b = res_b.json()
    assert data_b["classification"]["document_type"] == "TYPE_B_RADIOGRAPHY"
    assert data_b["classification"]["modality"] == "pulmonary"

    # 2. Pink/Purple Histopathology image (Type C)
    he_img = Image.new("RGB", (100, 100), color=(180, 50, 160))
    buf_he = io.BytesIO()
    he_img.save(buf_he, format="JPEG")
    buf_he.seek(0)
    res_c = client.post("/api/classify-document-type", files={"file": ("biopsy.jpg", buf_he, "image/jpeg")})
    assert res_c.status_code == 200
    data_c = res_c.json()
    assert data_c["classification"]["document_type"] == "TYPE_C_HISTOPATHOLOGY"
    assert data_c["classification"]["modality"] == "oncology"

    # 3. Lab Report text parser
    sample_lab_text = "CBC Report: Platelet Count: 42000 /uL, CRP: 48.5 mg/L, WBC: 14500 /uL"
    res_lab = client.post("/api/parse-lab-report", json={"text": sample_lab_text})
    assert res_lab.status_code == 200
    data_lab = res_lab.json()["parsed_report"]
    assert data_lab["document_type"] == "TYPE_A_LAB_REPORT"
    assert data_lab["critical_flags_detected"] is None
    assert data_lab["clinical_validated"] is False
    assert data_lab["extracted_biomarkers"]["platelet_count"]["normalized_value"] == 42000
    assert data_lab["extracted_biomarkers"]["crp_serum"]["normalized_value"] == 48.5
    assert data_lab["extracted_biomarkers"]["platelet_count"]["status"] == "NOT_INTERPRETED"
    assert data_lab["inferred_disease"] is None




