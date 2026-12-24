"""Phase 7.4: Tests for Model Registry, Version Management, and Approval Governance."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from src.model_evaluation import ModelEvaluator, create_evaluation_router
from src.model_registry import ModelRegistry, create_registry_router
from tests.test_training_scheduler import PASSWORD, PUBLIC_NPZ, client_for, login, make_app, public_pneumonia_png


def test_registry_lifecycle_permissions_and_integrity(tmp_path):
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    app.include_router(create_evaluation_router(evaluator))
    app.include_router(create_registry_router(registry))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")
        auth_store.create_user("viewer1", PASSWORD, "viewer")

    admin = login(app, "admin")
    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")
    viewer = login(app, "viewer1")

    with np.load(PUBLIC_NPZ) as data:
        tl = data["train_labels"].reshape(-1)
        zeros = [int(i) for i in np.where(tl == 0)[0][:2]]
        ones = [int(i) for i in np.where(tl == 1)[0][:2]]

    for split_key, idx, split, lbl, pid in (
        ("train_images", zeros[0], "train", 0, "reg-t0"),
        ("train_images", zeros[1], "train", 0, "reg-t1"),
        ("train_images", ones[0], "train", 1, "reg-t2"),
        ("train_images", ones[1], "train", 1, "reg-t3"),
        ("val_images", 0, "validation", 0, "reg-v0"),
    ):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "reg-snap-v1", "disease": "pneumonia", "modality": "pulmonary"}).json()
    job_id = admin.post("/api/training/jobs", json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2}).json()["id"]

    for _ in range(60):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            assert j["status"] == "completed", j
            break
        time.sleep(0.25)

    # Viewer cannot register
    assert viewer.post("/api/registry/versions", json={"job_id": job_id, "version": "1.0.0"}).status_code == 403

    # Researcher registers candidate
    reg_res = researcher.post("/api/registry/versions", json={"job_id": job_id, "version": "1.0.0", "parent_model_id": "pneumonia-public-v2"})
    assert reg_res.status_code == 201, reg_res.text
    ver = reg_res.json()
    vid = ver["id"]
    assert ver["status"] == "candidate"

    # Duplicate registration blocked
    assert researcher.post("/api/registry/versions", json={"job_id": job_id, "version": "1.0.1"}).status_code == 409

    # Submitting without evaluation is blocked
    assert researcher.post(f"/api/registry/versions/{vid}/submit").status_code == 400

    # Run evaluation (active model not loaded in test -> INSUFFICIENT_EVIDENCE)
    ev = researcher.post("/api/evaluations/run", json={"job_id": job_id, "use_benchmark_test": True, "max_samples": 10}).json()
    assert ev["recommendation"] == "INSUFFICIENT_EVIDENCE"

    # Submit for approval now succeeds
    sub = researcher.post(f"/api/registry/versions/{vid}/submit")
    assert sub.status_code == 200
    assert sub.json()["status"] == "pending_approval"

    # Researcher cannot approve
    assert researcher.post(f"/api/registry/versions/{vid}/approve", json={"notes": "ok"}).status_code == 403

    # Reviewer cannot approve INSUFFICIENT_EVIDENCE
    assert reviewer.post(f"/api/registry/versions/{vid}/approve", json={"notes": "ok"}).status_code == 400

    # Lineage includes external parent
    lineage = viewer.get(f"/api/registry/versions/{vid}/lineage").json()["lineage"]
    assert len(lineage) == 2 and lineage[1]["model_id"] == "pneumonia-public-v2"

    # Reject works
    rej = reviewer.post(f"/api/registry/versions/{vid}/reject", json={"reason": "Insufficient evidence for approval"})
    assert rej.status_code == 200 and rej.json()["status"] == "rejected"

    # Tamper weights -> verify_integrity fails and marks integrity_failed
    wpath = Path(ver["artifact_dir"]) / "weights.pt"
    wpath.write_bytes(b"corrupted")
    vchk = viewer.get(f"/api/registry/versions/{vid}").json()
    assert vchk["status"] == "rejected"
    ver_res = reviewer.post(f"/api/registry/versions/{vid}/verify").json()
    assert ver_res["valid"] is False
    assert ver_res["version"]["status"] == "integrity_failed"

    # Audit events logged
    events = viewer.get("/api/registry/events").json()
    assert events["total"] >= 4
    scheduler.stop()
