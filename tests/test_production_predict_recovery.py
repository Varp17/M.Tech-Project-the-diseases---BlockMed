"""Phase 7.8: Verify the REAL src/server.py /api/predict-image route and provenance atomicity."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_real_server_predict_image_and_process_restart(tmp_path):
    """Run two independent isolated Python subprocesses importing the ACTUAL src.server.app
    to verify real /api/predict-image, shared engine, baseline reconciliation, and process restart."""
    baseline_src = ROOT / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    bundle_copy = tmp_path / "baseline"
    shutil.copytree(baseline_src, bundle_copy)
    npz = ROOT / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"

    env = os.environ.copy()
    env.update({
        "BLOCKMED_AUTH_ENABLED": "0",
        "BLOCKMED_CHECKPOINT_DIR": str(tmp_path / "checkpoints"),
        "BLOCKMED_IMAGE_INTAKE_DB": str(tmp_path / "intake.db"),
        "BLOCKMED_IMAGE_INTAKE_DIR": str(tmp_path / "intake_images"),
        "BLOCKMED_ANNOTATION_DB": str(tmp_path / "annotations.db"),
        "BLOCKMED_CANDIDATES_DIR": str(tmp_path / "candidates"),
        "BLOCKMED_IMAGE_MODEL_DIR": str(bundle_copy),
        "BLOCKMED_LOCAL_MIRROR": "0",
        "BLOCKMED_BLOCKCHAIN_RPC_URL": "",
    })

    script = f"""
import io, json
import numpy as np
from PIL import Image
from fastapi.testclient import TestClient
import src.server as srv

with np.load(r"{npz}") as data:
    arr = np.asarray(data["test_images"][0], dtype=np.uint8)
buf = io.BytesIO()
Image.fromarray(arr).convert("L").save(buf, format="PNG")
png = buf.getvalue()

with TestClient(srv.app) as client:
    st = client.get("/api/status").json()
    act = st["model_activation"]
    assert act["same_inference_and_eval_engine"] is True, act
    assert act["identity_consistent"] is True, act
    assert act["runtime_evaluation_consistent"] is True, act
    assert act["active_model_id"] == act["runtime_model_id"] == act["evaluation_model_id"], act

    res = client.post(
        "/api/predict-image",
        files={{"file": ("xray.png", png, "image/png")}},
        data={{"modality": "pulmonary", "disease": "pneumonia"}},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["abstained"] is False, body
    assert body["provenance"]["model_id"] == act["active_model_id"]
    assert body["provenance"]["registry_identity_matches_prediction"] is True
    assert "activation_generation" in body["provenance"]
    print(json.dumps({{
        "active_model_id": act["active_model_id"],
        "registry_version_id": body["provenance"]["registry_version_id"],
        "activation_generation": body["provenance"]["activation_generation"],
        "registry_count": __import__("src.model_registry", fromlist=["get_model_registry"]).get_model_registry().list_versions()["total"],
    }}))
"""
    p1 = subprocess.run([sys.executable, "-c", script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)
    assert p1.returncode == 0, f"Subprocess 1 failed:\n{p1.stdout}\n{p1.stderr}"
    out1 = json.loads(p1.stdout.strip().splitlines()[-1])

    # Completely separate OS process restart against the exact same persistent storage
    p2 = subprocess.run([sys.executable, "-c", script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)
    assert p2.returncode == 0, f"Subprocess 2 failed:\n{p2.stdout}\n{p2.stderr}"
    out2 = json.loads(p2.stdout.strip().splitlines()[-1])

    assert out1["active_model_id"] == out2["active_model_id"]
    assert out1["registry_version_id"] == out2["registry_version_id"]
    assert out2["registry_count"] == 1  # Idempotent baseline import across process restarts


def test_verify_platform_quick_windows_resolution():
    """scripts/verify_platform.py --quick must succeed cleanly with cross-platform exe resolution."""
    proc = subprocess.run(
        [sys.executable, "scripts/verify_platform.py", "--quick"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "PASSED" in proc.stdout
