"""Phase 7.3: Tests for Independent Model Evaluation and Candidate-vs-Active Comparison."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from src.model_evaluation import ModelEvaluator, compute_binary_metrics, create_evaluation_router
from tests.test_training_scheduler import PASSWORD, PUBLIC_NPZ, client_for, login, make_app, public_pneumonia_png


def test_compute_binary_metrics():
    labels = [1, 1, 0, 0]
    probs = [0.9, 0.7, 0.2, 0.1]
    m = compute_binary_metrics(labels, probs)
    assert m["accuracy"] == 1.0
    assert m["sensitivity"] == 1.0
    assert m["specificity"] == 1.0
    assert m["roc_auc"] == 1.0
    assert m["confusion_matrix"] == {"tp": 2, "tn": 2, "fp": 0, "fn": 0}


def test_candidate_vs_active_evaluation_and_permissions(tmp_path):
    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr)
    app.include_router(create_evaluation_router(evaluator))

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
        ("train_images", zeros[0], "train", 0, "ev-t0"),
        ("train_images", zeros[1], "train", 0, "ev-t1"),
        ("train_images", ones[0], "train", 1, "ev-t2"),
        ("train_images", ones[1], "train", 1, "ev-t3"),
        ("val_images", 0, "validation", 0, "ev-v0"),
    ):
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "eval-snap-v1", "disease": "pneumonia", "modality": "pulmonary"}).json()
    job_res = admin.post("/api/training/jobs", json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2}).json()
    job_id = job_res["id"]

    for _ in range(60):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            assert j["status"] == "completed", j
            break
        time.sleep(0.25)

    # Viewer cannot run evaluation
    assert viewer.post("/api/evaluations/run", json={"job_id": job_id, "use_benchmark_test": True, "max_samples": 20}).status_code == 403

    # Researcher can run evaluation on public benchmark test set
    ev_res = researcher.post("/api/evaluations/run", json={"job_id": job_id, "use_benchmark_test": True, "max_samples": 20})
    assert ev_res.status_code == 200, ev_res.text
    ev = ev_res.json()
    assert ev["job_id"] == job_id
    assert ev["dataset_source"] == "public_benchmark_test"
    assert ev["sample_count"] == 20
    assert "accuracy" in ev["candidate_metrics"]
    assert "balanced_accuracy" in ev["candidate_metrics"]
    assert "accuracy_ci_95" in ev["candidate_metrics"]
    assert "confusion_matrix" in ev["candidate_metrics"]
    assert ev["recommendation"] in ("IMPROVED", "COMPARABLE", "REGRESSED", "INSUFFICIENT_EVIDENCE")

    # Without use_benchmark_test and with no governed test split, must NOT silently fall back
    no_fallback = researcher.post("/api/evaluations/run", json={"job_id": job_id, "use_benchmark_test": False, "max_samples": 20})
    assert no_fallback.status_code == 400

    # List & get endpoints work
    listed = viewer.get("/api/evaluations").json()
    assert listed["total"] >= 1
    assert viewer.get(f"/api/evaluations/candidate/{job_id}").status_code == 200
    scheduler.stop()


def test_real_active_pneumonia_model_comparison(tmp_path):
    """Regression test: actual artifacts/pneumonia-public-v2 model must evaluate without AttributeError."""
    from src.image_engine import ConfiguredResearchImageEngine
    from src.image_model import ResearchImageModel

    bundle_dir = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    if not bundle_dir.exists():
        return
    engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_dir), configured=True)
    assert engine.status()["available"] is True

    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    app.include_router(create_evaluation_router(evaluator))

    with client_for(app) as admin:
        assert admin.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 201
    admin = login(app, "admin")

    with np.load(PUBLIC_NPZ) as data:
        imgs = [data["test_images"][i] for i in range(4)]
        import io
        from PIL import Image
        encoded = []
        for img in imgs:
            buf = io.BytesIO()
            Image.fromarray(np.asarray(img, dtype=np.uint8)).convert("L").save(buf, format="PNG")
            encoded.append(buf.getvalue())

    probs, model_id, threshold, active_gen = evaluator._predict_active(encoded)
    assert probs is not None and len(probs) == 4
    assert model_id is not None
    assert 0.0 < threshold < 1.0
    assert active_gen is not None
    scheduler.stop()


def test_governed_snapshot_evaluation_end_to_end(tmp_path):
    """End-to-end governed test-split evaluation (use_benchmark_test=False) with real active model."""
    from src.image_engine import ConfiguredResearchImageEngine
    from src.image_model import ResearchImageModel

    bundle_dir = Path(__file__).resolve().parent.parent / "artifacts" / "pneumonia-public-v2"
    engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_dir), configured=True) if bundle_dir.exists() else None

    app, auth_store, _, gov_store, train_mgr, scheduler = make_app(tmp_path)
    evaluator = ModelEvaluator(gov_store, train_mgr, active_engine=engine)
    app.include_router(create_evaluation_router(evaluator))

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
        ev_zeros = [int(i) for i in np.where(test_l == 0)[0][:2]]
        ev_ones = [int(i) for i in np.where(test_l == 1)[0][:2]]

    samples = [
        ("train_images", t_zeros[0], "train", 0, "gov-t0"),
        ("train_images", t_zeros[1], "train", 0, "gov-t1"),
        ("train_images", t_ones[0], "train", 1, "gov-t2"),
        ("train_images", t_ones[1], "train", 1, "gov-t3"),
        ("val_images", 0, "validation", 0, "gov-v0"),
        ("test_images", ev_zeros[0], "test", 0, "gov-e0"),
        ("test_images", ev_zeros[1], "test", 0, "gov-e1"),
        ("test_images", ev_ones[0], "test", 1, "gov-e2"),
        ("test_images", ev_ones[1], "test", 1, "gov-e3"),
    ]
    for split_key, idx, split, lbl, pid in samples:
        up = researcher.post(
            "/api/intake/images",
            files={"file": (f"{pid}.png", public_pneumonia_png(split_key, idx), "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia", "patient_id": pid, "hospital_id": "site-a", "source": "dataset_image", "split": split},
        ).json()
        reviewer.post(f"/api/governance/authorization/{up['id']}/authorize", json={"revision": 1, "source": "public_benchmark_license", "evidence": "CC BY 4.0"})
        reviewer.post(f"/api/governance/reviews/{up['id']}", json={"revision": 2, "review_status": "approved", "reference_label": lbl, "reference_standard": "dataset_label"})

    snap = reviewer.post("/api/governance/snapshots", json={"version": "gov-eval-v1", "disease": "pneumonia", "modality": "pulmonary"}).json()
    job_res = admin.post("/api/training/jobs", json={"snapshot_id": snap["id"], "disease": "pneumonia", "epochs": 1, "batch_size": 2}).json()
    job_id = job_res["id"]

    for _ in range(60):
        j = admin.get(f"/api/training/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            assert j["status"] == "completed", j
            break
        time.sleep(0.25)

    ev_res = researcher.post(
        "/api/evaluations/run",
        json={"job_id": job_id, "snapshot_id": snap["id"], "use_benchmark_test": False, "min_samples": 4},
    )
    assert ev_res.status_code == 200, ev_res.text
    ev = ev_res.json()
    assert ev["dataset_source"] == "governed_test_snapshot"
    assert ev["sample_count"] == 4
    assert ev["candidate_metrics"]["accuracy"] >= 0.0
    if engine is not None:
        assert ev["active_metrics"] is not None
        assert ev["recommendation"] in ("IMPROVED", "COMPARABLE", "REGRESSED")
    scheduler.stop()
