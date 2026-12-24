"""Phase 7.3 / 7.3.1: Independent Model Evaluation and Candidate-vs-Active Comparison."""
from __future__ import annotations

import hashlib
import io
import json
import math
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
from fastapi import APIRouter, HTTPException, Query, Request
from PIL import Image
from pydantic import BaseModel, Field

from src.auth import require_roles
from src.dataset_governance import DatasetGovernanceStore, get_governance_store
from src.image_engine import ConfiguredResearchImageEngine
from src.image_model import preprocess_image_bytes
from src.image_training import ImageTrainingManager, get_training_manager

PUBLIC_BENCHMARK_NPZ = (
    Path(__file__).resolve().parent.parent / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"
)


class EvaluationRunInput(BaseModel):
    job_id: str = Field(..., min_length=4, max_length=128)
    snapshot_id: Optional[str] = Field(default=None, max_length=128)
    use_benchmark_test: bool = Field(default=False)
    max_samples: int = Field(default=100, ge=2, le=1000)
    min_samples: int = Field(default=10, ge=2, le=500)


def _compute_roc_auc(labels: list[int], probs: list[float]) -> Optional[float]:
    positives = sum(1 for y in labels if y == 1)
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return None
    pairs = sorted(zip(probs, labels), key=lambda x: x[0], reverse=True)
    tp = 0
    fp = 0
    prev_tpr = 0.0
    prev_fpr = 0.0
    auc = 0.0
    for _, y in pairs:
        if y == 1:
            tp += 1
        else:
            fp += 1
        tpr = tp / positives
        fpr = fp / negatives
        auc += (fpr - prev_fpr) * (tpr + prev_tpr) / 2.0
        prev_tpr = tpr
        prev_fpr = fpr
    return round(float(auc), 4)


def _compute_pr_auc(labels: list[int], probs: list[float]) -> Optional[float]:
    positives = sum(1 for y in labels if y == 1)
    if positives == 0:
        return None
    pairs = sorted(zip(probs, labels), key=lambda x: x[0], reverse=True)
    tp = 0
    fp = 0
    prev_recall = 0.0
    auc = 0.0
    for _, y in pairs:
        if y == 1:
            tp += 1
        else:
            fp += 1
        recall = tp / positives
        precision = tp / (tp + fp)
        auc += (recall - prev_recall) * precision
        prev_recall = recall
    return round(float(auc), 4)


def _wilson_ci(successes: int, total: int, z: float = 1.96) -> list[float]:
    if total == 0:
        return [0.0, 0.0]
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def compute_binary_metrics(labels: list[int], probs: list[float], threshold: float = 0.5) -> dict[str, Any]:
    if not labels:
        raise ValueError("Cannot compute metrics on empty test set")
    preds = [1 if p >= threshold else 0 for p in probs]
    tp = sum(1 for y, p in zip(labels, preds) if y == 1 and p == 1)
    tn = sum(1 for y, p in zip(labels, preds) if y == 0 and p == 0)
    fp = sum(1 for y, p in zip(labels, preds) if y == 0 and p == 1)
    fn = sum(1 for y, p in zip(labels, preds) if y == 1 and p == 0)
    total = len(labels)
    accuracy = (tp + tn) / total
    sensitivity = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    balanced_accuracy = (sensitivity + specificity) / 2.0
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = (2 * precision * sensitivity / (precision + sensitivity)) if (precision + sensitivity) > 0 else 0.0
    brier = sum((p - y) ** 2 for y, p in zip(labels, probs)) / total
    eps = 1e-7
    log_loss = -sum(
        y * math.log(max(eps, min(1.0 - eps, p))) + (1 - y) * math.log(max(eps, min(1.0 - eps, 1.0 - p)))
        for y, p in zip(labels, probs)
    ) / total
    return {
        "sample_count": total,
        "threshold": round(float(threshold), 4),
        "accuracy": round(float(accuracy), 4),
        "accuracy_ci_95": _wilson_ci(tp + tn, total),
        "balanced_accuracy": round(float(balanced_accuracy), 4),
        "sensitivity": round(float(sensitivity), 4),
        "specificity": round(float(specificity), 4),
        "precision": round(float(precision), 4),
        "f1_score": round(float(f1), 4),
        "roc_auc": _compute_roc_auc(labels, probs),
        "pr_auc": _compute_pr_auc(labels, probs),
        "brier_score": round(float(brier), 4),
        "log_loss": round(float(log_loss), 4),
        "confusion_matrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
    }


class ModelEvaluator:
    def __init__(
        self,
        governance: DatasetGovernanceStore,
        training_manager: ImageTrainingManager,
        active_engine: Optional[Any] = None,
    ):
        self.governance = governance
        self.training_manager = training_manager
        self.active_engine = active_engine if active_engine is not None else ConfiguredResearchImageEngine()
        self.db_path = governance.db_path
        self._init_schema()

    def attach_engine(self, engine: Any) -> None:
        """Bind the authoritative shared runtime inference engine."""
        self.active_engine = engine

    def status(self) -> dict[str, Any]:
        rt = self.active_engine.status() if self.active_engine is not None else {}
        return {
            "available": bool(rt.get("available")),
            "model_id": rt.get("model_id"),
            "disease": rt.get("disease"),
            "generation": rt.get("generation"),
        }

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_evaluations (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    disease TEXT NOT NULL,
                    dataset_source TEXT NOT NULL,
                    snapshot_id TEXT,
                    sample_count INTEGER NOT NULL,
                    candidate_metrics_json TEXT NOT NULL,
                    active_metrics_json TEXT,
                    comparison_json TEXT,
                    recommendation TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL
                )
                """
            )

    def _load_test_samples(
        self,
        *,
        snapshot_id: Optional[str],
        use_benchmark_test: bool,
        max_samples: int,
    ) -> tuple[str, Optional[str], list[bytes], list[int]]:
        if not use_benchmark_test:
            if not snapshot_id:
                raise HTTPException(status_code=400, detail="snapshot_id is required unless use_benchmark_test=true")
            snap = self.governance.get_snapshot(snapshot_id)
            ver = self.governance.verify_snapshot(snapshot_id)
            if not ver["valid"]:
                raise HTTPException(status_code=400, detail=f"Snapshot {snapshot_id} failed integrity verification")
            image_bytes_list: list[bytes] = []
            labels: list[int] = []
            with self.governance.connect() as conn:
                for item in snap.get("records", []):
                    if item.get("split") != "test":
                        continue
                    rec = conn.execute(
                        """
                        SELECT stored_filename, stored_sha256, review_status, research_auth_status,
                               withdrawn_at, revision
                        FROM image_intake WHERE id = ?
                        """,
                        (item["id"],),
                    ).fetchone()
                    if (
                        not rec
                        or rec["review_status"] != "approved"
                        or rec["research_auth_status"] != "authorized"
                        or rec["withdrawn_at"] is not None
                        or rec["revision"] != item["revision"]
                    ):
                        continue
                    p = Path(self.governance.intake.storage_dir) / rec["stored_filename"]
                    if not p.exists():
                        continue
                    raw = p.read_bytes()
                    if hashlib.sha256(raw).hexdigest() != rec["stored_sha256"]:
                        continue
                    image_bytes_list.append(raw)
                    labels.append(int(item["reference_label"]))
                    if len(image_bytes_list) >= max_samples:
                        break
            if not image_bytes_list:
                raise HTTPException(
                    status_code=400,
                    detail="No eligible governed test records in snapshot (explicit use_benchmark_test=true required for development benchmark)",
                )
            return "governed_test_snapshot", snapshot_id, image_bytes_list, labels

        if not PUBLIC_BENCHMARK_NPZ.exists():
            raise HTTPException(status_code=400, detail="Public benchmark test set not available")
        with np.load(PUBLIC_BENCHMARK_NPZ) as data:
            test_imgs = data["test_images"][:max_samples]
            test_lbls = data["test_labels"].reshape(-1)[:max_samples]
        encoded: list[bytes] = []
        for img in test_imgs:
            buf = io.BytesIO()
            Image.fromarray(np.asarray(img, dtype=np.uint8)).convert("L").save(buf, format="PNG")
            encoded.append(buf.getvalue())
        return (
            "public_benchmark_test",
            snapshot_id,
            encoded,
            [int(y) for y in test_lbls],
        )

    def _predict_candidate(self, weights_path: Path, image_bytes_list: list[bytes]) -> tuple[list[float], str, float]:
        from src.image_model import build_image_model

        manifest = json.loads((weights_path.parent / "manifest.json").read_text(encoding="utf-8"))
        architecture = manifest.get("architecture", "spatial_cnn_28")
        preprocessing = manifest.get("preprocessing", "gray_28x28_rgb_unit_v1")
        threshold = float(manifest.get("threshold", 0.5))
        model = build_image_model(architecture)
        checkpoint = torch.load(weights_path, map_location="cpu", weights_only=True)
        state_dict = checkpoint.get("model_state_dict", checkpoint) if isinstance(checkpoint, dict) else checkpoint
        model.load_state_dict(state_dict)
        model.eval()
        probs: list[float] = []
        with torch.no_grad():
            for i in range(0, len(image_bytes_list), 32):
                batch = np.stack([preprocess_image_bytes(b, preprocessing) for b in image_bytes_list[i : i + 32]], axis=0)
                tensor = torch.from_numpy(batch)
                logits = model(tensor)
                p = torch.sigmoid(logits).reshape(-1).cpu().numpy().tolist()
                probs.extend(float(v) for v in p)
        return probs, manifest.get("model_id", weights_path.parent.name), threshold

    def _predict_active(self, image_bytes_list: list[bytes]) -> tuple[Optional[list[float]], Optional[str], float, Optional[int]]:
        snap_fn = getattr(self.active_engine, "get_model_snapshot", None)
        if callable(snap_fn):
            active_model, active_gen = snap_fn()
        else:
            status = self.active_engine.status()
            active_model = getattr(self.active_engine, "_model", None) if status.get("available") else None
            active_gen = status.get("generation")
        if active_model is None:
            return None, None, 0.5, active_gen
        probs = [float(active_model.predict(b)) for b in image_bytes_list]
        return (
            probs,
            getattr(active_model, "model_id", None),
            float(getattr(active_model, "threshold", 0.5)),
            active_gen,
        )

    def evaluate_candidate(
        self,
        body: EvaluationRunInput,
        *,
        actor: Optional[dict] = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        job = self.training_manager.get_job(body.job_id)
        if job["status"] != "completed":
            raise HTTPException(status_code=400, detail=f"Job {body.job_id} is {job['status']}, expected completed")
        artifacts = self.training_manager.get_artifacts(body.job_id)
        if not artifacts.get("integrity_verified"):
            raise HTTPException(status_code=400, detail="Candidate artifact integrity verification failed")

        weights_path = Path(job["artifact_dir"]) / "weights.pt"
        if not weights_path.exists():
            raise HTTPException(status_code=404, detail="Candidate weights.pt not found")

        snap_id = body.snapshot_id or job.get("snapshot_id")
        dataset_source, used_snap_id, image_bytes_list, labels = self._load_test_samples(
            snapshot_id=snap_id,
            use_benchmark_test=body.use_benchmark_test,
            max_samples=body.max_samples,
        )

        cand_probs, cand_model_id, cand_threshold = self._predict_candidate(weights_path, image_bytes_list)
        cand_metrics = compute_binary_metrics(labels, cand_probs, threshold=cand_threshold)
        cand_metrics["model_id"] = cand_model_id

        active_probs, active_model_id, active_threshold, active_gen_before = self._predict_active(image_bytes_list)
        snap_fn = getattr(self.active_engine, "get_model_snapshot", None)
        if callable(snap_fn):
            after_model, active_gen_after = snap_fn()
            after_model_id = getattr(after_model, "model_id", None) if after_model is not None else None
        else:
            after_status = self.active_engine.status()
            active_gen_after = after_status.get("generation")
            after_model_id = after_status.get("model_id")
        active_changed = (active_gen_before != active_gen_after) or (active_model_id != after_model_id)
        active_metrics = (
            compute_binary_metrics(labels, active_probs, threshold=active_threshold)
            if active_probs is not None
            else None
        )
        if active_metrics is not None and active_model_id:
            active_metrics["model_id"] = active_model_id

        comparison: dict[str, Any] = {
            "duration_seconds": round(time.perf_counter() - t0, 3),
            "active_generation": active_gen_before,
            "active_model_changed_during_eval": bool(active_changed),
            "class_distribution": {
                "negative_0": sum(1 for y in labels if y == 0),
                "positive_1": sum(1 for y in labels if y == 1),
            },
        }
        if active_changed or len(set(labels)) < 2 or len(labels) < body.min_samples or active_metrics is None:
            recommendation = "INSUFFICIENT_EVIDENCE"
        else:
            comparison.update(
                {
                    "accuracy_delta": round(cand_metrics["accuracy"] - active_metrics["accuracy"], 4),
                    "balanced_accuracy_delta": round(
                        cand_metrics["balanced_accuracy"] - active_metrics["balanced_accuracy"], 4
                    ),
                    "sensitivity_delta": round(cand_metrics["sensitivity"] - active_metrics["sensitivity"], 4),
                    "specificity_delta": round(cand_metrics["specificity"] - active_metrics["specificity"], 4),
                    "f1_delta": round(cand_metrics["f1_score"] - active_metrics["f1_score"], 4),
                    "brier_delta": round(cand_metrics["brier_score"] - active_metrics["brier_score"], 4),
                }
            )
            if (
                comparison["balanced_accuracy_delta"] > 0.01
                and comparison["sensitivity_delta"] >= -0.02
                and comparison["specificity_delta"] >= -0.02
            ):
                recommendation = "IMPROVED"
            elif (
                comparison["balanced_accuracy_delta"] >= -0.02
                and comparison["sensitivity_delta"] >= -0.03
                and comparison["specificity_delta"] >= -0.03
            ):
                recommendation = "COMPARABLE"
            else:
                recommendation = "REGRESSED"

        eval_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        created_by = (actor or {}).get("username", "auto-evaluator")

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO model_evaluations (
                    id, job_id, candidate_id, disease, dataset_source, snapshot_id,
                    sample_count, candidate_metrics_json, active_metrics_json,
                    comparison_json, recommendation, status, error, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    body.job_id,
                    cand_model_id,
                    job["disease"],
                    dataset_source,
                    used_snap_id,
                    len(labels),
                    json.dumps(cand_metrics),
                    json.dumps(active_metrics) if active_metrics else None,
                    json.dumps(comparison),
                    recommendation,
                    "completed",
                    None,
                    now_iso,
                    created_by,
                ),
            )
        return self.get_evaluation(eval_id)

    def _row_to_dict(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "job_id": r["job_id"],
            "candidate_id": r["candidate_id"],
            "disease": r["disease"],
            "dataset_source": r["dataset_source"],
            "snapshot_id": r["snapshot_id"],
            "sample_count": r["sample_count"],
            "candidate_metrics": json.loads(r["candidate_metrics_json"]),
            "active_metrics": json.loads(r["active_metrics_json"]) if r["active_metrics_json"] else None,
            "comparison": json.loads(r["comparison_json"]) if r["comparison_json"] else {},
            "recommendation": r["recommendation"],
            "status": r["status"],
            "error": r["error"],
            "created_at": r["created_at"],
            "created_by": r["created_by"],
        }

    def get_evaluation(self, eval_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM model_evaluations WHERE id = ?", (eval_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evaluation not found")
        return self._row_to_dict(row)

    def list_evaluations(self, limit: int = 50) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM model_evaluations ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        items = [self._row_to_dict(r) for r in rows]
        return {"items": items, "total": len(items)}

    def latest_for_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM model_evaluations WHERE job_id = ? ORDER BY created_at DESC LIMIT 1",
                (job_id,),
            ).fetchone()
        return self._row_to_dict(row) if row else None


@lru_cache(maxsize=4)
def _cached_evaluator(db_path: str) -> ModelEvaluator:
    return ModelEvaluator(get_governance_store(), get_training_manager())


def get_model_evaluator() -> ModelEvaluator:
    return _cached_evaluator(str(get_governance_store().db_path))


def create_evaluation_router(evaluator: Optional[ModelEvaluator] = None) -> APIRouter:
    api = APIRouter(prefix="/api/evaluations", tags=["Independent model evaluation"])

    def ev() -> ModelEvaluator:
        return evaluator if evaluator is not None else get_model_evaluator()

    @api.get("")
    def list_evals(request: Request, limit: int = Query(50, ge=1, le=200)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return ev().list_evaluations(limit=limit)

    @api.post("/run")
    def run_eval(body: EvaluationRunInput, request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return ev().evaluate_candidate(body, actor=actor)

    @api.get("/candidate/{job_id}")
    def get_candidate_eval(job_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        res = ev().latest_for_job(job_id)
        if not res:
            raise HTTPException(status_code=404, detail="No evaluation found for candidate job")
        return res

    @api.get("/{eval_id}")
    def get_eval(eval_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return ev().get_evaluation(eval_id)

    return api


router = create_evaluation_router()
