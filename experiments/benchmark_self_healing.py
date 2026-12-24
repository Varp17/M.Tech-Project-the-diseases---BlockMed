"""Phase 7.5.3: Reproducible 30-trial controlled self-healing recovery benchmark."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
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
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.dataset_governance import DatasetGovernanceStore
from src.image_engine import ConfiguredResearchImageEngine
from src.image_intake import ImageIntakeStore
from src.image_model import PREPROCESSING, SPATIAL_ARCHITECTURE, build_image_model, write_image_bundle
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
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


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


def _register_approved(registry: ModelRegistry, bundle_dir: Path, version: str) -> dict:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    sha = hashlib.sha256((bundle_dir / "weights.pt").read_bytes()).hexdigest()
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
                vid, manifest["model_id"], version, manifest["disease"], None, None, None,
                str(bundle_dir), sha, "approved", None, "IMPROVED",
                "benchmark-researcher", now, "benchmark-reviewer", now, "Controlled benchmark fixture",
            ),
        )
    return registry.get_version(vid)


def main(trials: int = 30) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    png = _load_sample_png()
    rows: list[dict] = []
    actor = {"username": "benchmark-admin", "role": "admin"}

    for trial in range(1, trials + 1):
        with tempfile.TemporaryDirectory(prefix=f"bm_sh_{trial}_", ignore_cleanup_errors=True) as tmp:
            tpath = Path(tmp)
            bundle_a = tpath / "bundle_a"
            shutil.copytree(BASELINE_SRC, bundle_a)
            bundle_b = tpath / "bundle_b"
            torch.manual_seed(1000 + trial)
            net = build_image_model(SPATIAL_ARCHITECTURE)
            write_image_bundle(
                bundle_b,
                net.state_dict(),
                disease="pneumonia",
                threshold=0.5,
                training_metadata={
                    "data_source": "synthetic_test_fixture",
                    "annotation_manifest_sha256": "b" * 64,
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

            db_path = tpath / "gov.db"
            intake = ImageIntakeStore(db_path, tpath / "images")
            gov = DatasetGovernanceStore(intake)
            tm = ImageTrainingManager(gov, tpath / "candidates")
            engine = ConfiguredResearchImageEngine()
            ev = ModelEvaluator(gov, tm, active_engine=engine)
            reg = ModelRegistry(gov, tm, ev)
            act = ModelActivationManager(gov, reg, active_engine=engine, allow_fixture_bundles=True)

            rec_a = _register_approved(reg, bundle_a, "1.0.0")
            rec_b = _register_approved(reg, bundle_b, "2.0.0")

            act.activate(ActivationRequestInput(version_id=rec_a["id"], reason="baseline"), actor=actor)
            t0 = time.perf_counter()
            rep_a = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
            base_inf_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            act.activate(ActivationRequestInput(version_id=rec_b["id"], reason="candidate"), actor=actor)
            act_b_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
            cand_inf_ms = (time.perf_counter() - t0) * 1000.0

            # Controlled NaN failure on live candidate instance
            engine._model.predict = lambda _b: float("nan")
            t0 = time.perf_counter()
            rep_fail = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
            total_recovery_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            rep_post = engine.apply(png, {}, modality="pulmonary", disease="pneumonia")
            post_inf_ms = (time.perf_counter() - t0) * 1000.0

            recovered = bool(rep_fail.get("self_healing_recovery", {}).get("recovered"))
            consistent = bool(act.status("pneumonia")["identity_consistent"])
            post_ok = (not rep_post.get("abstained")) and rep_post.get("provenance", {}).get("model_id") == rec_a["model_id"]
            rows.append({
                "trial": trial,
                "seed": 1000 + trial,
                "baseline_model_id": rec_a["model_id"],
                "candidate_model_id": rec_b["model_id"],
                "baseline_inference_ms": round(base_inf_ms, 3),
                "candidate_activation_ms": round(act_b_ms, 3),
                "candidate_inference_ms": round(cand_inf_ms, 3),
                "recovery_ms": round(total_recovery_ms, 3),
                "post_recovery_inference_ms": round(post_inf_ms, 3),
                "recovered": recovered,
                "identity_consistent": consistent,
                "post_recovery_ok": post_ok,
            })

    csv_path = REPORTS_DIR / "self_healing_trials.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "experiment": "controlled_local_self_healing_benchmark",
        "trials": len(rows),
        "successful_recoveries": sum(1 for r in rows if r["recovered"] and r["post_recovery_ok"] and r["identity_consistent"]),
        "failed_recoveries": sum(1 for r in rows if not (r["recovered"] and r["post_recovery_ok"] and r["identity_consistent"])),
        "recovery_success_rate": round(
            sum(1 for r in rows if r["recovered"] and r["post_recovery_ok"] and r["identity_consistent"]) / len(rows), 4
        ),
        "environment": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "platform": platform.platform(),
            "cpu_count": __import__("os").cpu_count(),
        },
        "metrics_ms": {
            "baseline_inference_ms": _stats([r["baseline_inference_ms"] for r in rows]),
            "candidate_activation_ms": _stats([r["candidate_activation_ms"] for r in rows]),
            "candidate_inference_ms": _stats([r["candidate_inference_ms"] for r in rows]),
            "recovery_ms": _stats([r["recovery_ms"] for r in rows]),
            "post_recovery_inference_ms": _stats([r["post_recovery_inference_ms"] for r in rows]),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    json_path = REPORTS_DIR / "self_healing_summary.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(30)
