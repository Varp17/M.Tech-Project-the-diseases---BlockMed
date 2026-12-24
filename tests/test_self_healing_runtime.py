"""Phase 7.5.2: Real executable PyTorch runtime activation and autonomous self-healing tests."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from src.image_engine import ConfiguredResearchImageEngine
from src.image_model import (
    PREPROCESSING,
    SPATIAL_ARCHITECTURE,
    ResearchImageModel,
    build_image_model,
    write_image_bundle,
)
from src.model_activation import ActivationRequestInput, ModelActivationManager, create_activation_router
from src.model_evaluation import ModelEvaluator
from src.model_registry import ModelRegistry, create_registry_router
from tests.test_training_scheduler import PASSWORD, PUBLIC_NPZ, client_for, login, make_app


def _make_real_png() -> bytes:
    if PUBLIC_NPZ.exists():
        with np.load(PUBLIC_NPZ) as data:
            arr = np.asarray(data["test_images"][0], dtype=np.uint8)
        buf = io.BytesIO()
        Image.fromarray(arr).convert("L").save(buf, format="PNG")
        return buf.getvalue()
    arr = np.full((32, 32), 140, dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="L").save(buf, format="PNG")
    return buf.getvalue()


def _register_approved_bundle(registry: ModelRegistry, bundle_dir: Path, *, version: str, label: str, fixture: bool) -> dict:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    weights_sha = hashlib.sha256((bundle_dir / "weights.pt").read_bytes()).hexdigest()
    vid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    notes = "Explicit executable test fixture" if fixture else "Copied baseline bundle for isolated test"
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
                vid,
                manifest["model_id"],
                version,
                manifest["disease"],
                None,
                None,
                None,
                str(bundle_dir),
                weights_sha,
                "approved",
                None,
                "IMPROVED",
                "fixture-researcher",
                now,
                "fixture-reviewer",
                now,
                notes,
            ),
        )
    return registry.get_version(vid)


def _create_executable_model_b(target_dir: Path, *, seed: int = 42, threshold: float = 0.5) -> dict:
    torch.manual_seed(seed)
    net = build_image_model(SPATIAL_ARCHITECTURE)
    training_meta = {
        "data_source": "synthetic_test_fixture",
        "annotation_manifest_sha256": "a" * 64,
        "checkpoint_selection": "minimum_validation_log_loss",
        "threshold_policy": "fixed",
        "selected_epoch": 1,
        "epochs_requested": 1,
        "split_counts": {
            "train": {"images": 4, "patients": 4, "positive": 2, "negative": 2},
            "validation": {"images": 2, "patients": 2, "positive": 1, "negative": 1},
            "test": {"images": 2, "patients": 2, "positive": 1, "negative": 1},
        },
    }
    return write_image_bundle(
        target_dir,
        net.state_dict(),
        disease="pneumonia",
        threshold=threshold,
        training_metadata=training_meta,
        fixture_only=True,
        preprocessing=PREPROCESSING,
        architecture=SPATIAL_ARCHITECTURE,
    )


def test_real_runtime_activation_autonomous_recovery_and_startup_restore(tmp_path):
    baseline_src = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    # Copy baseline bundle into tmp_path so original artifacts are never modified.
    bundle_a = tmp_path / "bundle_a"
    shutil.copytree(baseline_src, bundle_a)
    bundle_b = tmp_path / "bundle_b"
    _create_executable_model_b(bundle_b)

    engine = ConfiguredResearchImageEngine()
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry, active_engine=engine, allow_fixture_bundles=True)
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
    admin = login(app, "admin")

    rec_a = _register_approved_bundle(registry, bundle_a, version="1.0.0", label="A", fixture=False)
    rec_b = _register_approved_bundle(registry, bundle_b, version="2.0.0", label="B", fixture=True)
    png = _make_real_png()

    # 1. Activate Model A and run genuine prediction
    t_act_a = time.perf_counter()
    res_a = admin.post("/api/activation/activate", json={"version_id": rec_a["id"], "reason": "Baseline activation"})
    assert res_a.status_code == 200, res_a.text
    act_a_ms = (time.perf_counter() - t_act_a) * 1000.0
    assert res_a.json()["identity_consistent"] is True
    assert res_a.json()["runtime_model_id"] == rec_a["model_id"]

    t_pred_a = time.perf_counter()
    rep_a = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
    pred_a_ms = (time.perf_counter() - t_pred_a) * 1000.0
    assert rep_a["abstained"] is False
    assert rep_a["provenance"]["model_id"] == rec_a["model_id"]

    # 2. Activate executable Model B and confirm live runtime identity changed
    t_act_b = time.perf_counter()
    res_b = admin.post("/api/activation/activate", json={"version_id": rec_b["id"], "reason": "Candidate activation"})
    assert res_b.status_code == 200, res_b.text
    act_b_ms = (time.perf_counter() - t_act_b) * 1000.0
    assert res_b.json()["runtime_model_id"] == rec_b["model_id"]
    assert res_b.json()["previous_model_id"] == rec_a["model_id"]
    assert res_b.json()["identity_consistent"] is True

    rep_b = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
    assert rep_b["abstained"] is False
    assert rep_b["provenance"]["model_id"] == rec_b["model_id"]

    # 3. Inject controlled NaN failure on live Model B instance (in-memory only, NO failure endpoint)
    def _boom(_bytes):
        return float("nan")

    assert engine._model is not None
    engine._model.predict = _boom
    t_fail = time.perf_counter()
    rep_fail = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
    recovery_total_ms = (time.perf_counter() - t_fail) * 1000.0

    # Assert autonomous self-healing recovery occurred inside apply()
    assert rep_fail.get("self_healing_recovery") is not None
    rec_info = rep_fail["self_healing_recovery"]
    assert rec_info["recovered"] is True
    assert rec_info["failed_model_id"] == rec_b["model_id"]
    assert rec_info["restored_model_id"] == rec_a["model_id"]
    assert registry.get_version(rec_b["id"])["status"] == "integrity_failed"
    assert engine.status()["model_id"] == rec_a["model_id"]
    assert engine.status()["available"] is True

    # 4. Subsequent valid prediction SUCCEEDS automatically using restored Model A
    t_post = time.perf_counter()
    rep_post = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
    post_pred_ms = (time.perf_counter() - t_post) * 1000.0
    assert rep_post["abstained"] is False
    assert rep_post["provenance"]["model_id"] == rec_a["model_id"]
    assert admin.get("/api/activation/incidents").json()["total"] == 1
    assert admin.get("/api/activation/status").json()["identity_consistent"] is True

    # 5. Stale failure notification for Model B must NOT disable restored Model A
    stale = activation.handle_technical_failure("pneumonia", "Delayed Model B error", failed_model_id=rec_b["model_id"])
    assert stale.get("ignored_stale_failure") is True
    assert engine.status()["model_id"] == rec_a["model_id"]
    assert engine.status()["available"] is True

    # 6. Startup restoration on a fresh ConfiguredResearchImageEngine restores Model A
    fresh_engine = ConfiguredResearchImageEngine()
    assert fresh_engine.status()["available"] is False
    restore_res = activation.attach_engine(fresh_engine, restore_persisted=True)
    assert restore_res["restored"] is True
    assert fresh_engine.status()["model_id"] == rec_a["model_id"]
    assert fresh_engine.status()["available"] is True

    # 7. Missing manifest.json MUST fail activation and preserve previous valid model
    bundle_missing_manifest = tmp_path / "bundle_no_manifest"
    _create_executable_model_b(bundle_missing_manifest, seed=99, threshold=0.55)
    rec_bad = _register_approved_bundle(registry, bundle_missing_manifest, version="3.0.0", label="Bad", fixture=True)
    (bundle_missing_manifest / "manifest.json").unlink()
    bad_res = admin.post("/api/activation/activate", json={"version_id": rec_bad["id"]})
    assert bad_res.status_code == 400
    assert fresh_engine.status()["model_id"] == rec_a["model_id"]

    # 8. Failure with NO remaining backup disables inference cleanly
    def _boom2(_bytes):
        raise RuntimeError("Corrupted active runtime weights")

    assert fresh_engine._model is not None
    fresh_engine._model.predict = _boom2
    rep_unavail = fresh_engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
    assert rep_unavail["self_healing_recovery"]["recovered"] is False
    assert fresh_engine.status()["available"] is False
    assert activation.status("pneumonia")["status"] == "unavailable"

    print(
        f"\n[SELF-HEALING METRICS] act_a={act_a_ms:.1f}ms pred_a={pred_a_ms:.1f}ms "
        f"act_b={act_b_ms:.1f}ms recovery={recovery_total_ms:.1f}ms post_pred={post_pred_ms:.1f}ms"
    )
    # 9. Persisted unavailable state must NOT silently reactivate env-configured model on startup
    env_engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_a), configured=True)
    activation.attach_engine(env_engine, restore_persisted=True)
    assert env_engine.status()["available"] is False
    scheduler.stop()


def test_canonical_identity_mismatch_rejected_and_generation_safe(tmp_path):
    """Non-canonical registry model_id must be rejected at activation, and old generations ignored."""
    baseline_src = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not baseline_src.exists():
        return

    bundle_a = tmp_path / "bundle_a"
    shutil.copytree(baseline_src, bundle_a)
    engine = ConfiguredResearchImageEngine()
    app, _, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry, active_engine=engine, allow_fixture_bundles=True)
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
    admin = login(app, "admin")

    # Insert legacy mismatched registry model_id (e.g. pneumonia-1.0.0-abcd1234)
    rec = _register_approved_bundle(registry, bundle_a, version="1.0.0", label="Legacy", fixture=False)
    with registry.connect() as conn:
        conn.execute("UPDATE model_registry_versions SET model_id = ? WHERE id = ?", ("pneumonia-1.0.0-legacy01", rec["id"]))

    res = admin.post("/api/activation/activate", json={"version_id": rec["id"]})
    assert res.status_code == 400
    assert "mismatch" in res.json()["detail"].lower()
    assert engine.status()["available"] is False

    # Restore canonical ID -> activation succeeds with identity_consistent=True and generation=1
    with registry.connect() as conn:
        conn.execute("UPDATE model_registry_versions SET model_id = ? WHERE id = ?", (rec["model_id"], rec["id"]))
    ok = admin.post("/api/activation/activate", json={"version_id": rec["id"]})
    assert ok.status_code == 200 and ok.json()["identity_consistent"] is True
    gen1 = ok.json()["activation_generation"]

    # Reactivate same model -> generation increments
    ok2 = admin.post("/api/activation/activate", json={"version_id": rec["id"]})
    assert ok2.status_code == 200 and ok2.json()["activation_generation"] == gen1 + 1

    # Delayed failure from old generation MUST be ignored
    stale = activation.handle_technical_failure(
        "pneumonia", "Old generation error", failed_model_id=rec["model_id"], failed_generation=gen1
    )
    assert stale.get("ignored_stale_failure") is True
    assert engine.status()["available"] is True
    scheduler.stop()
