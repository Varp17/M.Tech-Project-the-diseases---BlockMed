"""Tests for Phase 7.2: Automatic Training Scheduler, Missing Validation, Resource Deferral, and E2E Auto-Training."""

import io
from pathlib import Path
import time

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from src.auth import AuthStore, AuthenticationMiddleware, create_auth_router
from src.dataset_governance import DatasetGovernanceStore, create_governance_router
from src.image_intake import ImageIntakeStore, create_intake_router
from src.image_training import GovernedDatasetLoader, ImageTrainingManager, create_training_router
from src.training_scheduler import AutomaticTrainingScheduler, create_scheduler_router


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
    scheduler = AutomaticTrainingScheduler(gov_store, train_mgr)
    app = FastAPI()
    app.add_middleware(AuthenticationMiddleware, store=auth_store, enabled=True)
    app.include_router(create_auth_router(store=auth_store, enabled=True))
    app.include_router(create_intake_router(intake_store))
    app.include_router(create_governance_router(gov_store))
    app.include_router(create_training_router(train_mgr))
    app.include_router(create_scheduler_router(scheduler))
    return app, auth_store, intake_store, gov_store, train_mgr, scheduler


def client_for(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("127.0.0.1", 40000))


def login(app, username):
    c = client_for(app)
    res = c.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert res.status_code == 200
    c.headers["X-CSRF-Token"] = res.json()["csrf_token"]
    return c


def test_missing_validation_rejected_by_loader(tmp_path):
    app, auth_store, _, gov_store, _, _ = make_app(tmp_path)
    with client_for(app) as admin:
        admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")
    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    with np.load(PUBLIC_NPZ) as data:
        tl = data["train_labels"].reshape(-1)
        z = int(np.where(tl == 0)[0][0])
        o = int(np.where(tl == 1)[0][0])

    for idx, lbl, pid in ((z, 0, "mv-0"), (o, 1, "mv-1")):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png("train_images", idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "v-noval", "disease": "pneumonia", "modality": "pulmonary"}).json()
    with pytest.raises(HTTPException) as exc:
        GovernedDatasetLoader(gov_store).load_snapshot_dataset(snap["id"])
    assert exc.value.status_code == 400
    assert "validation" in exc.value.detail.lower()


def test_scheduler_defaults_permissions_and_end_to_end_automatic_training(tmp_path):
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    with client_for(app) as admin:
        s = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        assert s.status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")
        auth_store.create_user("viewer1", PASSWORD, "viewer")

    admin = login(app, "admin")
    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")
    viewer = login(app, "viewer1")

    # 1. Disabled by default
    st = admin.get("/api/scheduler/status").json()
    assert st["enabled"] is False
    assert st["scheduler_state"] == "disabled"

    # 2. Admin-only configuration & enable/disable
    assert viewer.put("/api/scheduler/config", json={"new_image_threshold": 4}).status_code == 403
    assert researcher.put("/api/scheduler/config", json={"new_image_threshold": 4}).status_code == 403
    assert researcher.post("/api/scheduler/enable").status_code == 403

    cfg_res = admin.put(
        "/api/scheduler/config",
        json={"trigger_mode": "threshold", "new_image_threshold": 4, "check_interval_minutes": 1, "min_hours_between_jobs": 0.0, "min_free_disk_mb": 64, "epochs": 2, "batch_size": 2},
    )
    assert cfg_res.status_code == 200

    # 3. Contribute 4 train (2 class 0, 2 class 1) + 1 val image
    with np.load(PUBLIC_NPZ) as data:
        tl = data["train_labels"].reshape(-1)
        zeros = [int(i) for i in np.where(tl == 0)[0][:2]]
        ones = [int(i) for i in np.where(tl == 1)[0][:2]]

    for split_key, idx, split, lbl, pid in (
        ("train_images", zeros[0], "train", 0, "auto-t0"),
        ("train_images", zeros[1], "train", 0, "auto-t1"),
        ("train_images", ones[0], "train", 1, "auto-t2"),
        ("train_images", ones[1], "train", 1, "auto-t3"),
        ("val_images", 0, "validation", 0, "auto-v0"),
    ):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    # 4. Dry-run reports ready without creating snapshot or job
    dry = researcher.post("/api/scheduler/dry-run").json()
    assert dry["triggered"] is False
    assert dry["dry_run"] is True
    assert dry["readiness"]["ready"] is True, dry["readiness"]["blocking_reasons"]
    assert len(gov_store.list_snapshots()["items"]) == 0

    # 5. Enable scheduler and wait for job (either background thread or manual check)
    admin.post("/api/scheduler/enable")
    chk = admin.post("/api/scheduler/check").json()
    job_id = chk["job"]["id"] if chk.get("triggered") else admin.get("/api/scheduler/status").json()["state"].get("pending_job_id")
    assert job_id is not None, chk

    job = None
    for _ in range(60):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            job = j
            break
        time.sleep(0.25)

    assert job is not None and job["status"] == "completed", job
    assert train_mgr.get_artifacts(job_id)["integrity_verified"] is True

    # 6. Same unchanged dataset does NOT trigger another job
    chk2 = admin.post("/api/scheduler/check").json()
    assert chk2["triggered"] is False
    assert any("unchanged" in r.lower() for r in chk2["readiness"]["blocking_reasons"])

    # 7. Resource deferral check
    admin.put("/api/scheduler/config", json={"min_free_disk_mb": 102400, "new_image_threshold": 4, "min_hours_between_jobs": 0.0})
    chk3 = admin.post("/api/scheduler/check").json()
    assert chk3["triggered"] is False
    assert any("disk" in r.lower() for r in chk3["readiness"]["blocking_reasons"])
    scheduler.stop()


def test_disabled_check_and_unattended_restart_recovery(tmp_path):
    """Verify disabled /check cannot train, and background thread + restart recovery run unattended."""
    from src.training_scheduler import AutomaticTrainingScheduler

    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    admin = login(app, "admin")
    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    with np.load(PUBLIC_NPZ) as data:
        tl = data["train_labels"].reshape(-1)
        zeros = [int(i) for i in np.where(tl == 0)[0][:2]]
        ones = [int(i) for i in np.where(tl == 1)[0][:2]]

    for split_key, idx, split, lbl, pid in (
        ("train_images", zeros[0], "train", 0, "unatt-t0"),
        ("train_images", zeros[1], "train", 0, "unatt-t1"),
        ("train_images", ones[0], "train", 1, "unatt-t2"),
        ("train_images", ones[1], "train", 1, "unatt-t3"),
        ("val_images", 0, "validation", 0, "unatt-v0"),
    ):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    # Disabled scheduler: /check must defer and not create snapshots/jobs
    admin.put("/api/scheduler/config", json={"trigger_mode": "threshold", "new_image_threshold": 4, "min_hours_between_jobs": 0.0, "min_free_disk_mb": 64, "epochs": 1, "batch_size": 2})
    chk_disabled = admin.post("/api/scheduler/check").json()
    assert chk_disabled["triggered"] is False
    assert "disabled" in chk_disabled["decision"]["reason"].lower()

    # Enable scheduler once; do NOT call /api/scheduler/check — wait for background thread
    en = admin.post("/api/scheduler/enable").json()
    assert en["enabled"] is True and en["thread_alive"] is True

    job_id = None
    for _ in range(40):
        st = admin.get("/api/scheduler/status").json()
        if st["state"].get("pending_job_id"):
            job_id = st["state"]["pending_job_id"]
            break
        if st["state"].get("last_successful_job_id"):
            break
        time.sleep(0.25)

    st_cur = admin.get("/api/scheduler/status").json()
    assert job_id is not None or st_cur["state"].get("last_successful_job_id") is not None, (st_cur["state"], st_cur["readiness"]["blocking_reasons"])
    if job_id:
        for _ in range(60):
            j = admin.get(f"/api/training/jobs/{job_id}").json()
            if j["status"] in ("completed", "failed", "cancelled"):
                assert j["status"] == "completed", j
                break
            time.sleep(0.25)

    st_done = admin.get("/api/scheduler/status").json()
    assert st_done["state"].get("last_trigger_source") == "automatic"
    assert st_done["state"].get("last_automatic_trigger_at") is not None
    scheduler.stop()

    # Simulate backend restart with a fresh AutomaticTrainingScheduler instance
    scheduler2 = AutomaticTrainingScheduler(gov_store, train_mgr)
    resumed = scheduler2.resume_if_enabled()
    assert resumed["enabled"] is True
    assert resumed["thread_alive"] is True
    assert resumed["scheduler_state"] in ("monitoring", "running")
    scheduler2.stop()
