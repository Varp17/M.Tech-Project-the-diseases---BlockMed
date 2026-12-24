"""Phase 7.8: Reproducible 30-trial application-level HTTP recovery benchmark.

Measures baseline inference, candidate activation, candidate inference, failure
detection + autonomous rollback through FastAPI TestClient POST /api/predict-image,
and post-recovery inference with warm-up separated from timed trials.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.dataset_governance import DatasetGovernanceStore
from src.image_engine import ConfiguredResearchImageEngine
from src.image_intake import ImageIntakeStore
from src.image_model import PREPROCESSING, SPATIAL_ARCHITECTURE, ResearchImageModel, build_image_model, write_image_bundle
from src.image_training import ImageTrainingManager
from src.model_activation import ActivationRequestInput, ModelActivationManager
from src.model_evaluation import ModelEvaluator
from src.model_registry import ModelRegistry

REPORTS_DIR = ROOT / "experiments" / "reports"
BASELINE_SRC = ROOT / "artifacts" / "pneumonia-public-v2"
PUBLIC_NPZ = ROOT / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"


def _percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    idx = (len(s) - 1) * (p / 100.0)
    lo, hi = math.floor(idx), math.ceil(idx)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (idx - lo)


def _stats(values: list[float]) -> dict[str, float]:
    return {
        "mean": round(statistics.mean(values), 3),
        "median": round(statistics.median(values), 3),
        "std": round(statistics.stdev(values), 3) if len(values) > 1 else 0.0,
        "min": round(min(values), 3),
        "max": round(max(values), 3),
        "p95": round(_percentile(values, 95.0), 3),
    }


def _load_sample_png() -> bytes:
    with np.load(PUBLIC_NPZ) as data:
        arr = np.asarray(data["test_images"][0], dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).convert("L").save(buf, format="PNG")
    return buf.getvalue()


def _register_approved(reg: ModelRegistry, bundle_dir: Path, version: str) -> dict:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    sha = hashlib.sha256((bundle_dir / "weights.pt").read_bytes()).hexdigest()
    vid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with reg.connect() as conn:
        conn.execute(
            """
            INSERT INTO model_registry_versions (
                id, model_id, version, disease, job_id, parent_model_id, snapshot_id,
                artifact_dir, weights_sha256, status, evaluation_id, evaluation_decision,
                created_by, created_at, approved_by, approved_at, approval_notes
            ) VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?, ?, 'approved', NULL, 'IMPROVED', ?, ?, ?, ?, ?)
            """,
            (vid, manifest["model_id"], version, manifest["disease"], str(bundle_dir), sha, "bench-user", now, "bench-reviewer", now, "App-level benchmark fixture"),
        )
    return reg.get_version(vid)


def main(trials: int = 30) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    png = _load_sample_png()
    actor = {"username": "bench-admin", "role": "admin"}
    rows: list[dict] = []

    for trial in range(0, trials + 1):  # trial 0 = warm-up (excluded from statistics)
        with tempfile.TemporaryDirectory(prefix=f"bm_app_{trial}_", ignore_cleanup_errors=True) as tmp:
            tp = Path(tmp)
            bundle_a = tp / "bundle_a"
            shutil.copytree(BASELINE_SRC, bundle_a)
            bundle_b = tp / "bundle_b"
            torch.manual_seed(2000 + trial)
            net = build_image_model(SPATIAL_ARCHITECTURE)
            write_image_bundle(
                bundle_b,
                net.state_dict(),
                disease="pneumonia",
                threshold=0.5,
                training_metadata={
                    "data_source": "synthetic_test_fixture",
                    "annotation_manifest_sha256": "d" * 64,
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

            intake = ImageIntakeStore(tp / "gov.db", tp / "images")
            gov = DatasetGovernanceStore(intake)
            tm = ImageTrainingManager(gov, tp / "candidates")
            engine = ConfiguredResearchImageEngine(model=ResearchImageModel.load(bundle_a), configured=True)
            ev = ModelEvaluator(gov, tm)
            ev.attach_engine(engine)
            reg = ModelRegistry(gov, tm, ev)
            act = ModelActivationManager(gov, reg, allow_fixture_bundles=True)
            act.attach_engine(engine, restore_persisted=True)

            rec_a_id = act.status("pneumonia")["active_model_id"]
            rec_b = _register_approved(reg, bundle_b, "2.0.0")

            app = FastAPI()

            @app.post("/api/predict-image")
            async def predict_image(file: UploadFile = File(...), modality: str = Form("pulmonary"), disease: str = Form("pneumonia")):
                content = await file.read()
                report = engine.apply(content, {}, modality=modality, disease=disease)
                act_st = act.status(disease=disease)
                served = report.get("provenance", {}).get("model_id")
                report.setdefault("provenance", {}).update({
                    "registry_identity_matches_prediction": bool(served and act_st.get("active_model_id") == served),
                    "identity_consistent": act_st.get("identity_consistent"),
                })
                return report

            with TestClient(app) as client:
                t0 = time.perf_counter()
                r_base = client.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
                base_ms = (time.perf_counter() - t0) * 1000.0

                t0 = time.perf_counter()
                act.activate(ActivationRequestInput(version_id=rec_b["id"], reason="bench-activate"), actor=actor)
                act_b_ms = (time.perf_counter() - t0) * 1000.0

                t0 = time.perf_counter()
                r_cand = client.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
                cand_ms = (time.perf_counter() - t0) * 1000.0

                assert engine._model is not None
                engine._model.predict = lambda _b: float("nan")
                t0 = time.perf_counter()
                r_fail = client.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
                recovery_ms = (time.perf_counter() - t0) * 1000.0

                t0 = time.perf_counter()
                r_post = client.post("/api/predict-image", files={"file": ("x.png", png, "image/png")}, data={"modality": "pulmonary", "disease": "pneumonia"})
                post_ms = (time.perf_counter() - t0) * 1000.0

            if trial == 0:
                continue  # discard warm-up

            fail_body = r_fail.json()
            post_body = r_post.json()
            st_after = act.status("pneumonia")
            rows.append({
                "trial": trial,
                "seed": 2000 + trial,
                "baseline_model_id": rec_a_id,
                "candidate_model_id": rec_b["model_id"],
                "baseline_http_ms": round(base_ms, 3),
                "candidate_activation_ms": round(act_b_ms, 3),
                "candidate_http_ms": round(cand_ms, 3),
                "recovery_http_ms": round(recovery_ms, 3),
                "post_recovery_http_ms": round(post_ms, 3),
                "recovered": bool(fail_body.get("self_healing_recovery", {}).get("recovered")),
                "identity_consistent": bool(st_after["identity_consistent"]),
                "runtime_eval_consistent": bool(st_after["runtime_evaluation_consistent"]),
                "post_recovery_ok": (
                    r_base.status_code == 200
                    and r_cand.status_code == 200
                    and not post_body.get("abstained")
                    and post_body.get("provenance", {}).get("model_id") == rec_a_id
                ),
            })

    csv_path = REPORTS_DIR / "ml_lifecycle_trials.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    ok_count = sum(1 for r in rows if r["recovered"] and r["post_recovery_ok"] and r["identity_consistent"] and r["runtime_eval_consistent"])
    summary = {
        "experiment": "controlled_application_http_self_healing_benchmark",
        "warmup_trials_excluded": 1,
        "trials": len(rows),
        "successful_recoveries": ok_count,
        "failed_recoveries": len(rows) - ok_count,
        "recovery_success_rate": round(ok_count / len(rows), 4),
        "environment": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
        },
        "metrics_ms": {
            "baseline_http_ms": _stats([r["baseline_http_ms"] for r in rows]),
            "candidate_activation_ms": _stats([r["candidate_activation_ms"] for r in rows]),
            "candidate_http_ms": _stats([r["candidate_http_ms"] for r in rows]),
            "recovery_http_ms": _stats([r["recovery_http_ms"] for r in rows]),
            "post_recovery_http_ms": _stats([r["post_recovery_http_ms"] for r in rows]),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    json_path = REPORTS_DIR / "ml_lifecycle_acceptance.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(30)
