"""Phase 7.6: Complete ML Lifecycle Integration and End-to-End Acceptance Tests."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import File, Form, UploadFile
import numpy as np
from PIL import Image

from src.image_engine import ConfiguredResearchImageEngine
from src.image_model import ResearchImageModel
from src.model_activation import ModelActivationManager, create_activation_router
from src.model_evaluation import ModelEvaluator, create_evaluation_router
from src.model_registry import ModelRegistry, create_registry_router
from tests.test_training_scheduler import PASSWORD, PUBLIC_NPZ, client_for, login, make_app, public_pneumonia_png


def test_governed_trained_candidate_loads_and_registers_with_canonical_id(tmp_path):
    """Genuine governed CPU training must produce a bundle loadable by ResearchImageModel.load()
    and registered under its exact canonical manifest model_id."""
    engine = ConfiguredResearchImageEngine()
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry, active_engine=engine)
    app.include_router(create_evaluation_router(evaluator))
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("reviewer1", PASSWORD, "reviewer")

    admin = login(app, "admin")
    researcher = login(app, "researcher1")
    reviewer = login(app, "reviewer1")

    with np.load(PUBLIC_NPZ) as data:
        tl = data["train_labels"].reshape(-1)
        t_zeros = [int(i) for i in np.where(tl == 0)[0][:2]]
        t_ones = [int(i) for i in np.where(tl == 1)[0][:2]]
        test_l = data["test_labels"].reshape(-1)
        e_zeros = [int(i) for i in np.where(test_l == 0)[0][:1]]
        e_ones = [int(i) for i in np.where(test_l == 1)[0][:1]]

    samples = [
        ("train_images", t_zeros[0], "train", 0, "lc-t0"),
        ("train_images", t_zeros[1], "train", 0, "lc-t1"),
        ("train_images", t_ones[0], "train", 1, "lc-t2"),
        ("train_images", t_ones[1], "train", 1, "lc-t3"),
        ("val_images", 0, "validation", 0, "lc-v0"),
        ("test_images", e_zeros[0], "test", 0, "lc-e0"),
        ("test_images", e_ones[0], "test", 1, "lc-e1"),
    ]
    for split_key, idx, split, lbl, pid in samples:
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "lc-snap-v1", "disease": "pneumonia", "modality": "pulmonary"}).json()
    job_id = admin.post("/api/training/jobs", json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2}).json()["id"]

    job = None
    for _ in range(80):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            job = j
            break
        time.sleep(0.25)

    assert job is not None and job["status"] == "completed", job
    cand_dir = Path(job["artifact_dir"])

    # 1. Production runtime loader MUST load the genuinely trained governed candidate
    loaded = ResearchImageModel.load(cand_dir)
    assert loaded.disease == "pneumonia"
    manifest = json.loads((cand_dir / "manifest.json").read_text(encoding="utf-8"))
    assert loaded.model_id == manifest["model_id"]
    assert manifest["training"]["split_counts"]["train"]["images"] == 4
    assert manifest["training"]["split_counts"]["validation"]["images"] == 1
    assert manifest["training"]["split_counts"]["test"]["images"] == 2

    # 2. Normal registration API preserves the canonical manifest model_id
    reg_res = researcher.post("/api/registry/versions", json={"job_id": job_id, "version": "1.0.0"})
    assert reg_res.status_code == 201, reg_res.text
    reg_ver = reg_res.json()
    assert reg_ver["model_id"] == manifest["model_id"]

    # 3. Governed evaluation works on the same candidate
    ev_res = researcher.post("/api/evaluations/run", json={"job_id": job_id, "snapshot_id": snap["id"], "use_benchmark_test": False, "min_samples": 2})
    assert ev_res.status_code == 200, ev_res.text
    assert ev_res.json()["dataset_source"] == "governed_test_snapshot"
    assert ev_res.json()["sample_count"] == 2
    scheduler.stop()


def test_archived_model_cannot_be_restored_on_startup(tmp_path):
    """Regression test: archiving an active model must block startup restoration."""
    baseline_src = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    bundle_a = tmp_path / "bundle_a"
    shutil.copytree(baseline_src, bundle_a)
    manifest = json.loads((bundle_a / "manifest.json").read_text(encoding="utf-8"))
    weights_sha = hashlib.sha256((bundle_a / "weights.pt").read_bytes()).hexdigest()

    engine = ConfiguredResearchImageEngine()
    app, _, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry, active_engine=engine)
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
    admin = login(app, "admin")

    vid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with registry.connect() as conn:
        conn.execute(
            """
            INSERT INTO model_registry_versions (
                id, model_id, version, disease, job_id, parent_model_id, snapshot_id,
                artifact_dir, weights_sha256, status, evaluation_id, evaluation_decision,
                created_by, created_at, approved_by, approved_at, approval_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                vid, manifest["model_id"], "1.0.0", "pneumonia", None, None, None,
                str(bundle_a), weights_sha, "approved", None, "IMPROVED",
                "seed-researcher", now, "seed-reviewer", now, "Isolated baseline copy",
            ),
        )

    assert admin.post("/api/activation/activate", json={"version_id": vid}).status_code == 200
    assert engine.status()["available"] is True

    # Archive the active model
    arch = admin.post(f"/api/registry/versions/{vid}/archive")
    assert arch.status_code == 200 and arch.json()["status"] == "archived"

    # Fresh engine startup restoration MUST NOT restore the archived model
    fresh_engine = ConfiguredResearchImageEngine()
    res = activation.attach_engine(fresh_engine, restore_persisted=True)
    assert res["diseases"]["pneumonia"]["restored"] is False
    assert fresh_engine.status()["available"] is False
    assert activation.status("pneumonia")["status"] == "unavailable"
    assert registry.get_version(vid)["status"] == "archived"
    scheduler.stop()


def test_shared_runtime_and_evaluation_engine_consistency(tmp_path):
    """Inference, evaluation, and activation must share the exact same runtime engine."""
    baseline_src = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    bundle_a = tmp_path / "bundle_a"
    shutil.copytree(baseline_src, bundle_a)
    engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_a), configured=True)

    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr)
    evaluator.attach_engine(engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry)
    activation.attach_engine(engine, restore_persisted=True)

    st = activation.status("pneumonia")
    assert st["same_inference_and_eval_engine"] is True
    assert st["runtime_available"] is True
    assert st["evaluation_available"] is True
    assert st["runtime_evaluation_consistent"] is True
    assert st["identity_consistent"] is True
    assert st["active_model_id"] == st["runtime_model_id"] == st["evaluation_model_id"]

    # Second startup reconciliation must be idempotent (no duplicate baseline registry rows)
    count_before = registry.list_versions()["total"]
    fresh_engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_a), configured=True)
    evaluator.attach_engine(fresh_engine)
    activation.attach_engine(fresh_engine, restore_persisted=True)
    assert registry.list_versions()["total"] == count_before
    st2 = activation.status("pneumonia")
    assert st2["identity_consistent"] is True
    assert st2["runtime_evaluation_consistent"] is True

    # Disabling the inference engine MUST immediately reflect in the evaluation engine
    fresh_engine.swap_model(None, reason="Simulated runtime outage")
    assert fresh_engine.status()["available"] is False
    assert evaluator.status()["available"] is False
    st3 = activation.status("pneumonia")
    assert st3["runtime_available"] is False
    assert st3["evaluation_available"] is False
    assert st3["runtime_evaluation_consistent"] is True
    scheduler.stop()


def test_predict_image_api_self_healing_end_to_end(tmp_path):
    """Verify baseline reconciliation, activation, prediction provenance, autonomous recovery,
    and post-recovery prediction through the actual /api/predict-image endpoint contract."""
    from src.image_model import PREPROCESSING, SPATIAL_ARCHITECTURE, build_image_model, write_image_bundle
    import torch

    baseline_src = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    bundle_a = tmp_path / "bundle_a"
    shutil.copytree(baseline_src, bundle_a)
    bundle_b = tmp_path / "bundle_b"
    torch.manual_seed(77)
    net = build_image_model(SPATIAL_ARCHITECTURE)
    write_image_bundle(
        bundle_b,
        net.state_dict(),
        disease="pneumonia",
        threshold=0.5,
        training_metadata={
            "data_source": "synthetic_test_fixture",
            "annotation_manifest_sha256": "c" * 64,
            "checkpoint_selection": "minimum_validation_log_loss",
            "threshold_policy": "fixed",
            "selected_epoch": 1,
            "epochs_requested": 1,
            "split_counts": {
                "train": {"images": 4, "patients": 4, "positive": 2, "negative": 2},
                "validation": {"images": 2, "patients": 2, "positive": 1, "negative": 1},
                "test": {"images": 2, "patients": 2, "positive": 1, "negative": 1},
            },
        },
        fixture_only=True,
        preprocessing=PREPROCESSING,
        architecture=SPATIAL_ARCHITECTURE,
    )

    engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_a), configured=True)
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry, active_engine=engine, allow_fixture_bundles=True)
    activation.attach_engine(engine, restore_persisted=True)
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    @app.post("/api/predict-image")
    async def _predict_image(file: UploadFile = File(...), modality: str = Form("pulmonary"), disease: str = Form("pneumonia")):
        content = await file.read()
        report = engine.apply(content, {}, modality=modality, disease=disease)
        act_st = activation.status(disease=disease)
        report.setdefault("provenance", {}).update({
            "registry_version_id": act_st.get("active_version_id"),
            "identity_consistent": act_st.get("identity_consistent"),
        })
        return report

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
    admin = login(app, "admin")

    # Baseline reconciled automatically at startup
    rec_a_id = activation.status("pneumonia")["active_model_id"]
    assert rec_a_id is not None
    assert activation.status("pneumonia")["identity_consistent"] is True

    # Register & approve Model B via DB fixture (clearly marked synthetic_test_fixture)
    manifest_b = json.loads((bundle_b / "manifest.json").read_text(encoding="utf-8"))
    sha_b = hashlib.sha256((bundle_b / "weights.pt").read_bytes()).hexdigest()
    vid_b = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with registry.connect() as conn:
        conn.execute(
            """
            INSERT INTO model_registry_versions (
                id, model_id, version, disease, job_id, parent_model_id, snapshot_id,
                artifact_dir, weights_sha256, status, evaluation_id, evaluation_decision,
                created_by, created_at, approved_by, approved_at, approval_notes
            ) VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?, ?, 'approved', NULL, 'IMPROVED', ?, ?, ?, ?, ?)
            """,
            (vid_b, manifest_b["model_id"], "2.0.0-fixture", "pneumonia", str(bundle_b), sha_b, "fixture-user", now, "fixture-reviewer", now, "Explicit test fixture"),
        )

    png = public_pneumonia_png("test_images", 0)

    # 1. Baseline prediction via /api/predict-image
    r0 = admin.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
    assert r0.status_code == 200 and r0.json()["provenance"]["model_id"] == rec_a_id

    # 2. Activate Model B
    act_b = admin.post("/api/activation/activate", json={"version_id": vid_b, "reason": "Test candidate switch"})
    assert act_b.status_code == 200 and act_b.json()["runtime_model_id"] == manifest_b["model_id"]
    assert act_b.json()["identity_consistent"] is True

    # 3. Candidate prediction via /api/predict-image
    r1 = admin.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
    assert r1.status_code == 200 and r1.json()["provenance"]["model_id"] == manifest_b["model_id"]

    # 4. Controlled failure triggered through /api/predict-image -> autonomous rollback
    assert engine._model is not None
    engine._model.predict = lambda _b: float("nan")
    rf = admin.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
    assert rf.status_code == 200
    assert rf.json()["self_healing_recovery"]["recovered"] is True
    assert rf.json()["self_healing_recovery"]["restored_model_id"] == rec_a_id

    # 5. Restored prediction succeeds via /api/predict-image with restored Model A identity
    r2 = admin.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
    assert r2.status_code == 200 and r2.json()["abstained"] is False
    assert r2.json()["provenance"]["model_id"] == rec_a_id
    assert r2.json()["provenance"]["identity_consistent"] is True
    assert registry.get_version(vid_b)["status"] == "integrity_failed"

    # 6. Restart persistence restores Model A and keeps Model B quarantined
    restarted_engine = ConfiguredResearchImageEngine()
    activation.attach_engine(restarted_engine, restore_persisted=True)
    assert restarted_engine.status()["model_id"] == rec_a_id
    assert restarted_engine.status()["available"] is True
    scheduler.stop()


def test_register_candidate_refuses_corrupt_or_missing_manifest(tmp_path):
    """Registry must never invent a fallback model_id when manifest.json is missing or tampered."""
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    app.include_router(create_registry_router(registry))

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
        ("train_images", zeros[0], "train", 0, "cm-t0"),
        ("train_images", zeros[1], "train", 0, "cm-t1"),
        ("train_images", ones[0], "train", 1, "cm-t2"),
        ("train_images", ones[1], "train", 1, "cm-t3"),
        ("val_images", 0, "validation", 0, "cm-v0"),
    ):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "cm-snap-v1", "disease": "pneumonia", "modality": "pulmonary"}).json()
    job_id = admin.post("/api/training/jobs", json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2}).json()["id"]
    for _ in range(80):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            assert j["status"] == "completed", j
            break
        time.sleep(0.25)

    # Remove manifest.json and verify registration fails with 400 (no fake fallback model_id)
    (Path(j["artifact_dir"]) / "manifest.json").unlink()
    res = researcher.post("/api/registry/versions", json={"job_id": job_id, "version": "1.0.0"})
    assert res.status_code == 400
    scheduler.stop()
