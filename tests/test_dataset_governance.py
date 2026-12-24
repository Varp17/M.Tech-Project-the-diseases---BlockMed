"""Tests for Phase 6: Image Review, Training Eligibility, Leakage Prevention, Withdrawal, and Snapshots."""

import io
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image

from src.auth import AuthStore, AuthenticationMiddleware, create_auth_router
from src.dataset_governance import DatasetGovernanceStore, create_governance_router
from src.image_intake import ImageIntakeStore, create_intake_router


ORIGIN = "http://127.0.0.1"
PASSWORD = "fixture-only long password 123!"
PUBLIC_NPZ = Path(__file__).resolve().parents[1] / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"


def public_pneumonia_png(split_key: str = "train_images", index: int = 0) -> bytes:
    with np.load(PUBLIC_NPZ) as data:
        arr = data[split_key][index]
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def make_app(tmp_path):
    auth_store = AuthStore(tmp_path / "auth.sqlite3")
    intake_store = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    gov_store = DatasetGovernanceStore(intake_store)
    app = FastAPI()
    app.add_middleware(AuthenticationMiddleware, store=auth_store, enabled=True)
    app.include_router(create_auth_router(store=auth_store, enabled=True))
    app.include_router(create_intake_router(intake_store))
    app.include_router(create_governance_router(gov_store))
    return app, auth_store, intake_store, gov_store


def client_for(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("127.0.0.1", 40000))


def login(app, username, password=PASSWORD):
    c = client_for(app)
    res = c.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    c.headers["X-CSRF-Token"] = res.json()["csrf_token"]
    return c


def test_review_workflow_self_approval_prevention_concurrency_and_roles(tmp_path):
    app, auth_store, _, _ = make_app(tmp_path)
    with client_for(app) as admin:
        setup = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        assert setup.status_code == 201
        admin.headers["X-CSRF-Token"] = setup.json()["csrf_token"]

        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")
        auth_store.create_user("viewer1", PASSWORD, "viewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")
    viewer = login(app, "viewer1")

    # Researcher submits public PneumoniaMNIST train image
    up1 = researcher.post(
        "/api/intake/images",
        files={"file": ("train0.png", public_pneumonia_png("train_images", 0), "image/png")},
        data={
            "modality": "pulmonary", "disease": "pneumonia",
            "patient_id": "subj-gov-01", "hospital_id": "site-a",
            "source": "dataset_image", "split": "train", "dataset_name": "PneumoniaMNIST",
        },
    )
    assert up1.status_code == 201, up1.text
    rec1 = up1.json()

    # Viewer and Researcher cannot review
    assert viewer.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={"revision": 1, "review_status": "approved", "reference_label": 1, "reference_standard": "dataset_label"},
    ).status_code == 403
    assert researcher.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={"revision": 1, "review_status": "approved", "reference_label": 1, "reference_standard": "dataset_label"},
    ).status_code == 403

    # Invalid reference labels rejected (422)
    assert reviewer.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={"revision": 1, "review_status": "approved", "reference_label": None, "reference_standard": "dataset_label"},
    ).status_code == 422
    assert reviewer.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={"revision": 1, "review_status": "rejected", "rejection_reason": ""},
    ).status_code == 422

    # Reviewer authorizes and approves researcher's contribution -> becomes training_eligible=True
    auth_ok = reviewer.post(
        f"/api/governance/authorization/{rec1['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0 PneumoniaMNIST"},
    )
    assert auth_ok.status_code == 200
    assert auth_ok.json()["research_authorization"]["status"] == "authorized"

    ok_rev = reviewer.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={
            "revision": 2, "review_status": "approved",
            "reference_label": 1, "reference_standard": "dataset_label",
            "comment": "Verified pneumonia reference label",
        },
    )
    assert ok_rev.status_code == 200, ok_rev.text
    approved = ok_rev.json()
    assert approved["review_status"] == "approved"
    assert approved["training_eligible"] is True
    assert approved["revision"] == 3
    assert approved["reviewed_by"]["username"] == "reviewer1"

    # Concurrent stale revision conflict -> 409
    stale = reviewer.post(
        f"/api/governance/reviews/{rec1['id']}",
        json={"revision": 1, "review_status": "rejected", "rejection_reason": "stale edit"},
    )
    assert stale.status_code == 409

    # Self-approval prevention: reviewer1 submits own image and tries to approve it -> 403
    up_self = reviewer.post(
        "/api/intake/images",
        files={"file": ("train1.png", public_pneumonia_png("train_images", 1), "image/png")},
        data={
            "modality": "pulmonary", "disease": "pneumonia",
            "patient_id": "subj-gov-02", "hospital_id": "site-a",
            "source": "dataset_image", "split": "train",
        },
    )
    assert up_self.status_code == 201
    self_id = up_self.json()["id"]
    self_approve = reviewer.post(
        f"/api/governance/reviews/{self_id}",
        json={"revision": 1, "review_status": "approved", "reference_label": 0, "reference_standard": "dataset_label"},
    )
    assert self_approve.status_code == 403


def test_public_benchmark_holdout_exclusion_and_eligibility_reasons(tmp_path):
    app, auth_store, intake_store, gov_store = make_app(tmp_path)
    with client_for(app) as admin:
        setup = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        admin.headers["X-CSRF-Token"] = setup.json()["csrf_token"]
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    # Public PneumoniaMNIST test image submitted as split='train' -> blocked (409)
    test_png = public_pneumonia_png("test_images", 0)
    blocked = researcher.post(
        "/api/intake/images",
        files={"file": ("leak.png", test_png, "image/png")},
        data={
            "modality": "pulmonary", "disease": "pneumonia",
            "patient_id": "subj-leak-1", "hospital_id": "site-a",
            "source": "dataset_image", "split": "train",
        },
    )
    assert blocked.status_code == 409

    # Same public test image submitted into split='test' -> allowed, approved, but training_eligible=False
    ok_test = researcher.post(
        "/api/intake/images",
        files={"file": ("holdout.png", test_png, "image/png")},
        data={
            "modality": "pulmonary", "disease": "pneumonia",
            "patient_id": "subj-holdout-1", "hospital_id": "site-a",
            "source": "dataset_image", "split": "test",
        },
    )
    assert ok_test.status_code == 201
    rec = ok_test.json()
    rev = reviewer.post(
        f"/api/governance/reviews/{rec['id']}",
        json={"revision": 1, "review_status": "approved", "reference_label": 0, "reference_standard": "dataset_label"},
    ).json()
    assert rev["review_status"] == "approved"
    assert rev["training_eligible"] is False
    assert any("partition" in r for r in rev["eligibility_reasons"])


def test_snapshots_withdrawal_integrity_and_restart_persistence(tmp_path):
    app, auth_store, _, gov_store = make_app(tmp_path)
    with client_for(app) as admin:
        setup = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        admin.headers["X-CSRF-Token"] = setup.json()["csrf_token"]
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")
    admin = login(app, "admin")

    # Ingest and approve two images (1 train, 1 validation)
    r1 = researcher.post(
        "/api/intake/images",
        files={"file": ("t0.png", public_pneumonia_png("train_images", 2), "image/png")},
        data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-1", "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
    ).json()
    r2 = researcher.post(
        "/api/intake/images",
        files={"file": ("v0.png", public_pneumonia_png("val_images", 0), "image/png")},
        data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-2", "hospital_id": "site-a", "source": "dataset_image", "split": "validation"},
    ).json()

    reviewer.post(
        f"/api/governance/authorization/{r1['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
    )
    reviewer.post(
        f"/api/governance/authorization/{r2['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
    )
    reviewer.post(
        f"/api/governance/reviews/{r1['id']}",
        json={"revision": 2, "review_status": "approved", "reference_label": 1, "reference_standard": "dataset_label"},
    )
    reviewer.post(
        f"/api/governance/reviews/{r2['id']}",
        json={"revision": 2, "review_status": "approved", "reference_label": 0, "reference_standard": "dataset_label"},
    )

    # Create snapshot v1.0
    snap1 = reviewer.post(
        "/api/governance/snapshots",
        json={"version": "v1.0", "disease": "pneumonia", "modality": "pulmonary", "description": "Initial cohort"},
    )
    assert snap1.status_code == 201, snap1.text
    s1 = snap1.json()
    assert s1["train_count"] == 1
    assert s1["validation_count"] == 1
    assert s1["total_records"] == 2
    # Validation label 0 must NOT satisfy training class-distribution readiness!
    assert gov_store.health_summary()["training_ready"] is False
    assert gov_store.health_summary()["readiness_by_disease"]["pneumonia"]["training_ready"] is False

    # Verify snapshot integrity
    ver1 = reviewer.get(f"/api/governance/snapshots/{s1['id']}/verify").json()
    assert ver1["valid"] is True
    assert ver1["manifest_hash_verified"] is True

    # Admin-only export
    assert reviewer.get(f"/api/governance/snapshots/{s1['id']}/export").status_code == 403
    assert admin.get(f"/api/governance/snapshots/{s1['id']}/export").status_code == 200

    # Withdraw r1 -> excludes from training, invalidates v1.0, flags model lineage
    wd = researcher.post(
        f"/api/governance/withdraw/{r1['id']}",
        json={"revision": 3, "withdrawal_reason": "Site requested exclusion"},
    )
    assert wd.status_code == 200, wd.text
    wd_body = wd.json()
    assert wd_body["record"]["review_status"] == "withdrawn"
    assert wd_body["record"]["training_eligible"] is False
    assert s1["id"] in wd_body["affected_snapshot_ids"]
    assert wd_body["lineage_flagged"] is True

    ver_after = reviewer.get(f"/api/governance/snapshots/{s1['id']}/verify").json()
    assert ver_after["valid"] is False
    assert ver_after["invalidated"] is True
    assert r1["id"] in ver_after["withdrawn_record_ids"]

    # Restart persistence: open fresh stores on same DB and storage_dir
    fresh_intake = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    fresh_gov = DatasetGovernanceStore(fresh_intake)
    summary = fresh_gov.health_summary()
    assert summary["withdrawn"] == 1
    assert summary["training_eligible"] == 0
    assert summary["latest_dataset_version"] == "v1.0"
    assert summary["latest_snapshot_invalidated"] is True


def test_training_readiness_requires_valid_verified_balanced_snapshot(tmp_path):
    app, auth_store, _, gov_store = make_app(tmp_path)
    with client_for(app) as admin:
        setup = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        admin.headers["X-CSRF-Token"] = setup.json()["csrf_token"]
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    # 1. Approve one class-1 train image without creating a snapshot -> NOT ready
    r1 = researcher.post(
        "/api/intake/images",
        files={"file": ("t0.png", public_pneumonia_png("train_images", 4), "image/png")},
        data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-r1", "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
    ).json()
    assert r1["research_authorization"]["status"] == "pending"
    reviewer.post(
        f"/api/governance/authorization/{r1['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
    )
    reviewer.post(
        f"/api/governance/reviews/{r1['id']}",
        json={"revision": 2, "review_status": "approved", "reference_label": 1, "reference_standard": "dataset_label"},
    )
    sum_no_snap = gov_store.health_summary()
    assert sum_no_snap["training_ready"] is False
    assert any("No verified dataset snapshot" in r for r in sum_no_snap["blocking_reasons"])

    # 2. Snapshot with only class 1 -> NOT ready (missing class 0)
    s_unbal = reviewer.post(
        "/api/governance/snapshots",
        json={"version": "v1.0-unbal", "disease": "pneumonia", "modality": "pulmonary"},
    ).json()
    sum_unbal = gov_store.health_summary()
    assert sum_unbal["training_ready"] is False
    assert any("both classes" in r for r in sum_unbal["blocking_reasons"])

    # 3. Add class-0 train image and create balanced snapshot v1.1 -> READY
    r0 = researcher.post(
        "/api/intake/images",
        files={"file": ("t1.png", public_pneumonia_png("train_images", 5), "image/png")},
        data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-r0", "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
    ).json()
    reviewer.post(
        f"/api/governance/authorization/{r0['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
    )
    reviewer.post(
        f"/api/governance/reviews/{r0['id']}",
        json={"revision": 2, "review_status": "approved", "reference_label": 0, "reference_standard": "dataset_label"},
    )
    s_bal = reviewer.post(
        "/api/governance/snapshots",
        json={"version": "v1.1-bal", "disease": "pneumonia", "modality": "pulmonary"},
    ).json()
    sum_ready = gov_store.health_summary()
    assert sum_ready["training_ready"] is True
    assert sum_ready["blocking_reasons"] == []
    assert sum_ready["readiness_by_disease"]["pneumonia"]["training_ready"] is True
    assert sum_ready["readiness_by_disease"]["melanoma"]["training_ready"] is False

    # 4. Subsequent label correction makes v1.1-bal outdated -> verify_snapshot flags outdated & readiness drops
    reviewer.post(
        f"/api/governance/reviews/{r0['id']}",
        json={"revision": 3, "review_status": "approved", "reference_label": 1, "reference_standard": "radiologist_consensus", "comment": "Corrected label"},
    )
    ver_outdated = reviewer.get(f"/api/governance/snapshots/{s_bal['id']}/verify").json()
    assert ver_outdated["valid"] is False
    assert ver_outdated["outdated"] is True
    assert len(ver_outdated["outdated_records"]) == 1
    assert gov_store.health_summary()["training_ready"] is False


def test_unavailable_benchmark_fails_closed_and_authorization_revocation(tmp_path, monkeypatch):
    from src.dataset_governance import _load_public_benchmark_hashes

    app, auth_store, _, gov_store = make_app(tmp_path)
    with client_for(app) as admin:
        setup = admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        admin.headers["X-CSRF-Token"] = setup.json()["csrf_token"]
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    # Ingest, authorize & approve while benchmark is available
    r1 = researcher.post(
        "/api/intake/images",
        files={"file": ("t6.png", public_pneumonia_png("train_images", 6), "image/png")},
        data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-auth-1", "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
    ).json()
    assert r1["research_authorization"]["status"] == "pending"
    reviewer.post(
        f"/api/governance/authorization/{r1['id']}/authorize",
        json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"},
    )
    reviewer.post(
        f"/api/governance/reviews/{r1['id']}",
        json={"revision": 2, "review_status": "approved", "reference_label": 1, "reference_standard": "dataset_label"},
    )
    snap = reviewer.post(
        "/api/governance/snapshots",
        json={"version": "v1.0-auth", "disease": "pneumonia", "modality": "pulmonary"},
    ).json()

    # Revoke authorization -> excludes from training & invalidates snapshot
    rev = researcher.post(
        f"/api/governance/authorization/{r1['id']}/revoke",
        json={"revision": 3, "withdrawal_reason": "Authorization expired"},
    )
    assert rev.status_code == 200
    assert rev.json()["record"]["research_authorization"]["status"] == "revoked"
    assert rev.json()["record"]["training_eligible"] is False
    assert snap["id"] in rev.json()["affected_snapshot_ids"]
    assert gov_store.verify_snapshot(snap["id"])["valid"] is False

    # Missing benchmark file fails closed
    monkeypatch.setenv("BLOCKMED_PUBLIC_BENCHMARK_NPZ", str(tmp_path / "missing.npz"))
    _load_public_benchmark_hashes.cache_clear()
    try:
        blocked = researcher.post(
            "/api/intake/images",
            files={"file": ("t7.png", public_pneumonia_png("train_images", 7), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": "p-miss-1", "hospital_id": "site-a", "source": "dataset_image", "split": "train"},
        )
        assert blocked.status_code == 409
        assert "unavailable" in blocked.json()["detail"].lower()
        assert gov_store.health_summary()["training_ready"] is False
    finally:
        monkeypatch.delenv("BLOCKMED_PUBLIC_BENCHMARK_NPZ", raising=False)
        _load_public_benchmark_hashes.cache_clear()
