"""Phase 7.5: Tests for Controlled Model Activation and Self-Healing Rollback."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from src.model_activation import ModelActivationManager, create_activation_router
from src.model_evaluation import ModelEvaluator
from src.model_registry import ModelRegistry, create_registry_router
from tests.test_training_scheduler import PASSWORD, client_for, login, make_app


def _seed_approved_model(tmp_path, registry: ModelRegistry, version: str, name: str) -> str:
    mdir = tmp_path / "models" / name
    mdir.mkdir(parents=True, exist_ok=True)
    wpath = mdir / "weights.pt"
    content = f"fixture-weights-{name}".encode("utf-8")
    wpath.write_bytes(content)
    sha = hashlib.sha256(content).hexdigest()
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
                vid, f"pneumonia-{name}", version, "pneumonia", None, None, None,
                str(mdir), sha, "approved", None, "IMPROVED",
                "fixture-researcher", now, "fixture-reviewer", now, "Explicit test fixture",
            ),
        )
    return vid


def test_activation_rollback_and_self_healing_recovery(tmp_path):
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr)
    registry = ModelRegistry(gov_store, train_mgr, evaluator)
    activation = ModelActivationManager(gov_store, registry)
    app.include_router(create_registry_router(registry))
    app.include_router(create_activation_router(activation))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
        auth_store.create_user("researcher1", PASSWORD, "researcher")
        auth_store.create_user("viewer1", PASSWORD, "viewer")

    admin = login(app, "admin")
    researcher = login(app, "researcher1")
    viewer = login(app, "viewer1")

    v1 = _seed_approved_model(tmp_path, registry, "1.0.0", "v1")
    v2 = _seed_approved_model(tmp_path, registry, "2.0.0", "v2")

    # Viewer and researcher cannot activate
    assert viewer.post("/api/activation/activate", json={"version_id": v1}).status_code == 403
    assert researcher.post("/api/activation/activate", json={"version_id": v1}).status_code == 403

    # Activate v1
    r1 = admin.post("/api/activation/activate", json={"version_id": v1, "reason": "Initial baseline"})
    assert r1.status_code == 200, r1.text
    assert r1.json()["active_version_id"] == v1

    # Activate v2 -> v1 retained as previous_version_id
    r2 = admin.post("/api/activation/activate", json={"version_id": v2, "reason": "Promote v2"})
    assert r2.status_code == 200
    assert r2.json()["active_version_id"] == v2
    assert r2.json()["previous_version_id"] == v1

    # Manual rollback to v1
    rb = admin.post("/api/activation/rollback", json={"target_version_id": v1, "reason": "Operator test rollback"})
    assert rb.status_code == 200
    assert rb.json()["active_version_id"] == v1
    assert rb.json()["previous_version_id"] == v2

    # Re-activate v2, then simulate technical failure -> automatic self-healing rollback to v1
    assert admin.post("/api/activation/activate", json={"version_id": v2}).status_code == 200
    inc = activation.handle_technical_failure("pneumonia", "Simulated NaN inference logits")
    assert inc["recovered"] is True
    assert inc["restored_version_id"] == v1
    assert registry.get_version(v2)["status"] == "integrity_failed"
    assert activation.status("pneumonia")["active_version_id"] == v1

    # History and incidents recorded
    assert viewer.get("/api/activation/history").json()["total"] >= 4
    assert viewer.get("/api/activation/incidents").json()["total"] == 1
    assert viewer.get("/api/activation/health").json()["activation_status"] == "active"

    # Second failure with no remaining recovery model -> status becomes unavailable
    inc2 = activation.handle_technical_failure("pneumonia", "No backup available")
    assert inc2["recovered"] is False
    assert activation.status("pneumonia")["status"] == "unavailable"
    scheduler.stop()
