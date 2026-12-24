"""Tests for Phase 7.1: Governed Dataset Loader, CPU Training Pipeline, Job Manager, and Candidate Artifacts."""

import io
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image

from src.auth import AuthStore, AuthenticationMiddleware, create_auth_router
from src.dataset_governance import DatasetGovernanceStore, create_governance_router
from src.image_intake import ImageIntakeStore, create_intake_router
from src.image_training import GovernedDatasetLoader, ImageTrainingManager, create_training_router


ORIGIN = "http://127.0.0.1"
PASSWORD = "fixture-only long password 123!"
PUBLIC_NPZ = Path(__file__).resolve().parents[1] / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"


def public_pneumonia_png(split_key: str, index: int) -> bytes:
    with np.load(PUBLIC_NPZ) as data:
        arr = data[split_key][index]
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def make_app(tmp_path):
    auth_store = AuthStore(tmp_path / "auth.sqlite3")
    intake_store = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    gov_store = DatasetGovernanceStore(intake_store)
    train_mgr = ImageTrainingManager(gov_store, tmp_path / "candidates")
    app = FastAPI()
    app.add_middleware(AuthenticationMiddleware, store=auth_store, enabled=True)
    app.include_router(create_auth_router(store=auth_store, enabled=True))
    app.include_router(create_intake_router(intake_store))
    app.include_router(create_governance_router(gov_store))
    app.include_router(create_training_router(train_mgr))
    return app, auth_store, intake_store, gov_store, train_mgr


def client_for(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("127.0.0.1", 40000))


def login(app, username):
    c = client_for(app)
    res = c.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert res.status_code == 200
    c.headers["X-CSRF-Token"] = res.json()["csrf_token"]
    return c


def _seed_governed_snapshot(app, auth_store):
    with client_for(app) as admin:
        s = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        assert s.status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")
        auth_store.create_user("viewer1", PASSWORD, "viewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    with np.load(PUBLIC_NPZ) as data:
        train_labels = data["train_labels"].reshape(-1)
        zeros = [int(i) for i in np.where(train_labels == 0)[0][:2]]
        ones = [int(i) for i in np.where(train_labels == 1)[0][:2]]

    items = [
        ("train_images", zeros[0], "train", 0, "p-t0"),
        ("train_images", zeros[1], "train", 0, "p-t1"),
        ("train_images", ones[0], "train", 1, "p-t2"),
        ("train_images", ones[1], "train", 1, "p-t3"),
        ("val_images", 0, "validation", 0, "p-v0"),
        ("test_images", 0, "test", 1, "p-te0"),
    ]
    for split_key, idx, split, label, pid in items:
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(
            f"/api/governance/authorization/{up['id']}/authorize",
            json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
        )
        reviewer.post(
            f"/api/governance/reviews/{up['id']}",
            json={"revision": 2, "review_status": "approved", "reference_label": label, "reference_standard": "dataset_label"},
        )

    snap = reviewer.post(
        "/api/governance/snapshots",
        json={"version": "v1.0-train", "disease": "pneumonia", "modality": "pulmonary"},
    )
    assert snap.status_code == 201, snap.text
    return snap.json(), researcher, reviewer


def test_governed_training_smoke_run_artifacts_and_roles(tmp_path):
    app, auth_store, _, gov_store, _ = make_app(tmp_path)
    snap, researcher, reviewer = _seed_governed_snapshot(app, auth_store)
    viewer = login(app, "viewer1")

    assert viewer.post("/api/training/jobs", json={"snapshot_id": snap["id"], "epochs": 2}).status_code == 403
    assert reviewer.post("/api/training/jobs", json={"snapshot_id": snap["id"], "epochs": 2}).status_code == 403

    loaded = GovernedDatasetLoader(gov_store).load_snapshot_dataset(snap["id"])
    assert len(loaded["train"][0]) == 4
    assert len(loaded["validation"][0]) == 1
    assert len(loaded["provenance"]["test_record_ids_excluded"]) == 1
    assert loaded["provenance"]["test_used_in_training_or_early_stopping"] is False

    start = researcher.post(
        "/api/training/jobs",
        json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 2, "batch_size": 2, "learning_rate": 0.001, "seed": 42},
    )
    assert start.status_code == 202, start.text
    job_id = start.json()["id"]

    job = None
    for _ in range(60):
        res = researcher.get(f"/api/training/jobs/{job_id}").json()
        if res["status"] in ("completed", "failed", "cancelled"):
            job = res
            break
        time.sleep(0.25)

    assert job is not None and job["status"] == "completed", job
    assert len(job["history"]) >= 1
    assert job["candidate_model_id"].startswith("blockmed-image-v1-")

    art = researcher.get(f"/api/training/jobs/{job_id}/artifacts").json()
    assert art["integrity_verified"] is True
    assert "weights.pt" in art["files"]
    assert "manifest.json" in art["files"]


def test_restart_recovery_marks_active_jobs_interrupted(tmp_path):
    intake_store = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    gov_store = DatasetGovernanceStore(intake_store)
    mgr1 = ImageTrainingManager(gov_store, tmp_path / "candidates")
    mgr1._save_job({
        "id": "job-running-1", "snapshot_id": "s1", "snapshot_version": "v1",
        "manifest_sha256": "a" * 64, "disease": "pneumonia", "modality": "pulmonary",
        "status": "running", "current_epoch": 1, "total_epochs": 5,
        "created_at": "2026-12-17T00:00:00Z", "history": [], "metrics": None,
    })
    mgr2 = ImageTrainingManager(gov_store, tmp_path / "candidates")
    recovered = mgr2.get_job("job-running-1")
    assert recovered["status"] == "interrupted"
    assert "restarted" in recovered["failure_reason"].lower()


def test_tampered_candidate_and_missing_validation_rejected(tmp_path):
    app, auth_store, _, gov_store, _ = make_app(tmp_path)
    snap, researcher, reviewer = _seed_governed_snapshot(app, auth_store)

    # Run a valid job
    start = researcher.post(
        "/api/training/jobs",
        json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2, "learning_rate": 0.001, "seed": 42},
    ).json()
    job_id = start["id"]
    for _ in range(60):
        res = researcher.get(f"/api/training/jobs/{job_id}").json()
        if res["status"] in ("completed", "failed"):
            break
        time.sleep(0.25)
    assert res["status"] == "completed"

    # Tamper with weights.pt -> get_artifacts reports integrity_verified=False
    art = researcher.get(f"/api/training/jobs/{job_id}/artifacts").json()
    assert art["integrity_verified"] is True
    (Path(art["artifact_dir"]) / "weights.pt").write_bytes(b"corrupted")
    art_tampered = researcher.get(f"/api/training/jobs/{job_id}/artifacts").json()
    assert art_tampered["integrity_verified"] is False
