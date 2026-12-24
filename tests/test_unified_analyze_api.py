"""Regression tests for Analyze image API routes (/api/predict-image & /api/predict-derma)."""
from pathlib import Path

from fastapi.testclient import TestClient

from src.auth import auth_enabled
from src.server import app

ROOT = Path(__file__).resolve().parents[1]


def _headers(client: TestClient) -> dict[str, str]:
    base = {"Origin": "http://127.0.0.1:8000"}
    if not auth_enabled():
        return base
    resp = client.post(
        "/api/auth/login",
        json={"username": "varunpatil0217", "password": "BlockMed@2026!Admin"},
        headers=base,
    )
    assert resp.status_code == 200, resp.text
    return {**base, "X-CSRF-Token": resp.json()["csrf_token"]}


def test_predict_image_accepts_pulmonary_modality_and_rejects_chest_xray():
    sample = ROOT / "artifacts" / "browser-qa" / "public-research-input.png"
    assert sample.exists()
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    headers = _headers(client)
    data = sample.read_bytes()

    bad = client.post(
        "/api/predict-image",
        files={"file": ("cxr.png", data, "image/png")},
        data={"disease": "pneumonia", "modality": "chest_xray"},
        headers=headers,
    )
    assert bad.status_code == 400
    assert "Unsupported modality" in bad.json()["detail"]

    ok = client.post(
        "/api/predict-image",
        files={"file": ("cxr.png", data, "image/png")},
        data={"disease": "pneumonia", "modality": "pulmonary"},
        headers=headers,
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["disease"] == "pneumonia"
    assert body["modality"] == "pulmonary"
    assert body["clinical_use"] is False


def test_predict_derma_returns_seven_class_probabilities_and_handles_errors():
    sample = ROOT / "artifacts" / "demo_images" / "skin_nv_test_0.png"
    assert sample.exists()
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    headers = _headers(client)

    ok = client.post(
        "/api/predict-derma",
        files={"file": ("skin.png", sample.read_bytes(), "image/png")},
        headers=headers,
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["disease"] == "skin_lesion"
    assert len(body["probabilities"]) == 7
    assert abs(sum(body["probabilities"].values()) - 1.0) < 0.01
    assert body["clinical_use"] is False

    corrupt = client.post(
        "/api/predict-derma",
        files={"file": ("bad.png", b"not-an-image", "image/png")},
        headers=headers,
    )
    assert corrupt.status_code == 400

    empty = client.post(
        "/api/predict-derma",
        files={"file": ("empty.png", b"", "image/png")},
        headers=headers,
    )
    assert empty.status_code == 400
