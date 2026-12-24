"""Phase 7.1: Governed dataset loader, CPU/GPU image training pipeline, job manager, and candidate artifacts."""

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import tempfile
import threading
import time
from typing import Any, Dict, List, Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from src.auth import require_roles
from src.dataset_governance import DatasetGovernanceStore, get_governance_store
from src.evaluation import binary_classification_metrics
from src.image_model import (
    ARCHITECTURE,
    PREPROCESSING,
    SPATIAL_ARCHITECTURE,
    build_image_model,
    manifest_model_id,
    preprocess_image_bytes,
)


SUPPORTED_TRAINING_DISEASES = {"pneumonia"}
ACTIVE_JOB_STATUSES = ("queued", "preparing_dataset", "running", "validating")


class TrainingJobConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    snapshot_id: str = Field(min_length=1, max_length=128)
    disease: Literal["pneumonia"] = "pneumonia"
    parent_model_id: Optional[str] = Field(default=None, max_length=256)
    architecture: Literal[ARCHITECTURE, SPATIAL_ARCHITECTURE] = SPATIAL_ARCHITECTURE
    epochs: int = Field(default=4, ge=1, le=50)
    batch_size: int = Field(default=16, ge=2, le=128)
    learning_rate: float = Field(default=1e-3, ge=1e-5, le=0.1)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    early_stopping_patience: int = Field(default=3, ge=1, le=20)


def _atomic_write_bytes(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".cand-", suffix=".tmp", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, destination)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json(destination: Path, payload: Any) -> bytes:
    raw = (json.dumps(payload, indent=2, allow_nan=False) + "\n").encode("utf-8")
    _atomic_write_bytes(destination, raw)
    return raw


class GovernedDatasetLoader:
    """Loads verified, immutable dataset snapshots for training without test-set leakage."""

    def __init__(self, governance: DatasetGovernanceStore):
        self.governance = governance

    def load_snapshot_dataset(self, snapshot_id: str, preprocessing=PREPROCESSING) -> Dict[str, Any]:
        snap = self.governance.get_snapshot(snapshot_id)
        verification = self.governance.verify_snapshot(snapshot_id)
        if not verification["valid"]:
            raise HTTPException(
                status_code=409,
                detail=f"Snapshot {snap['version']} failed verification: invalidated={verification['invalidated']}, outdated={verification['outdated']}",
            )
        if snap["disease"] not in SUPPORTED_TRAINING_DISEASES:
            raise HTTPException(
                status_code=400,
                detail=f"Disease '{snap['disease']}' is not yet supported for image training",
            )

        train_x, train_y = [], []
        val_x, val_y = [], []
        train_ids, val_ids, test_ids = [], [], []
        seen_patients: Dict[str, str] = {}

        with self.governance.connect() as conn:
            for entry in snap["records"]:
                record = self.governance.intake.get(entry["id"])
                if record.get("review_status") != "approved":
                    raise HTTPException(status_code=409, detail=f"Record {entry['id']} is no longer approved")
                if (record.get("research_authorization") or {}).get("status") != "authorized":
                    raise HTTPException(status_code=409, detail=f"Record {entry['id']} lacks active research authorization")

                pid = record["patient_id"]
                sp = record["split"]
                if pid in seen_patients and seen_patients[pid] != sp:
                    raise HTTPException(status_code=409, detail=f"Cross-split patient leakage detected for {pid}")
                seen_patients[pid] = sp

                if sp == "test":
                    test_ids.append(entry["id"])
                    continue

                if sp == "train":
                    elig = self.governance.evaluate_training_eligibility(record, conn=conn)
                    if not elig["eligible"]:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Training record {entry['id']} is ineligible: {'; '.join(elig['reasons'])}",
                        )

                img_bytes = self.governance.intake.read_stored_image(entry["id"])
                tensor = preprocess_image_bytes(img_bytes, preprocessing)
                label = int(record["reference_label"])
                if sp == "train":
                    train_x.append(tensor)
                    train_y.append(label)
                    train_ids.append(entry["id"])
                elif sp == "validation":
                    val_x.append(tensor)
                    val_y.append(label)
                    val_ids.append(entry["id"])

        if len(train_x) < 2 or set(train_y) != {0, 1}:
            raise HTTPException(
                status_code=400,
                detail="Training partition must contain at least 2 images with both classes (0 and 1) represented",
            )
        if len(val_x) < 1:
            raise HTTPException(
                status_code=400,
                detail="Validation partition must contain at least 1 approved image; training metrics cannot substitute for validation",
            )

        return {
            "snapshot": snap,
            "train": (np.asarray(train_x, dtype=np.float32), np.asarray(train_y, dtype=np.int64)),
            "validation": (
                np.asarray(val_x, dtype=np.float32) if val_x else np.empty((0, 3, 128, 128), dtype=np.float32),
                np.asarray(val_y, dtype=np.int64) if val_y else np.empty((0,), dtype=np.int64),
            ),
            "provenance": {
                "snapshot_id": snap["id"],
                "version": snap["version"],
                "manifest_sha256": snap["manifest_sha256"],
                "disease": snap["disease"],
                "modality": snap["modality"],
                "train_record_ids": train_ids,
                "validation_record_ids": val_ids,
                "test_record_ids_excluded": test_ids,
                "test_used_in_training_or_early_stopping": False,
            },
        }


class ImageTrainingManager:
    """Persistent background training job manager with atomic candidate artifact storage."""

    def __init__(self, governance: DatasetGovernanceStore, candidates_dir: str | Path | None = None):
        self.governance = governance
        self.loader = GovernedDatasetLoader(governance)
        default_cand = Path(__file__).resolve().parents[1] / "artifacts" / "candidates"
        self.candidates_dir = Path(candidates_dir or os.environ.get("BLOCKMED_CANDIDATES_DIR", default_cand)).resolve()
        self.candidates_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._cancel_events: Dict[str, threading.Event] = {}
        self._migrate_and_recover()

    @contextmanager
    def connect(self):
        with self.governance.connect() as conn:
            yield conn

    def _migrate_and_recover(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS image_training_jobs (
                    id TEXT PRIMARY KEY,
                    snapshot_id TEXT NOT NULL,
                    manifest_sha256 TEXT NOT NULL,
                    disease TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    status TEXT NOT NULL,
                    parent_model_id TEXT,
                    current_epoch INTEGER NOT NULL DEFAULT 0,
                    total_epochs INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    artifact_dir TEXT,
                    document TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS training_jobs_status ON image_training_jobs(status);
                CREATE INDEX IF NOT EXISTS training_jobs_created ON image_training_jobs(created_at);
            """)
            # Mark any jobs left active across a process restart as interrupted
            rows = conn.execute(
                "SELECT id, document FROM image_training_jobs WHERE status IN ('queued', 'preparing_dataset', 'running', 'validating')"
            ).fetchall()
            for r in rows:
                doc = json.loads(r["document"])
                doc["status"] = "interrupted"
                doc["completed_at"] = now
                doc["failure_reason"] = "Server restarted while training job was active"
                conn.execute(
                    "UPDATE image_training_jobs SET status = 'interrupted', completed_at = ?, document = ? WHERE id = ?",
                    (now, json.dumps(doc), r["id"]),
                )

    def _save_job(self, job: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO image_training_jobs (
                    id, snapshot_id, manifest_sha256, disease, modality, status,
                    parent_model_id, current_epoch, total_epochs, created_at,
                    started_at, completed_at, artifact_dir, document
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status, current_epoch=excluded.current_epoch,
                    started_at=excluded.started_at, completed_at=excluded.completed_at,
                    artifact_dir=excluded.artifact_dir, document=excluded.document""",
                (
                    job["id"], job["snapshot_id"], job["manifest_sha256"], job["disease"],
                    job["modality"], job["status"], job.get("parent_model_id"),
                    job["current_epoch"], job["total_epochs"], job["created_at"],
                    job.get("started_at"), job.get("completed_at"), job.get("artifact_dir"),
                    json.dumps(job),
                ),
            )

    def _get_device_info(self) -> dict:
        try:
            import torch
            cuda = torch.cuda.is_available()
            return {"device": "cuda" if cuda else "cpu", "cuda_available": cuda, "platform": platform.platform()}
        except ImportError:
            return {"device": "cpu", "cuda_available": False, "platform": platform.platform()}

    def start_job(self, config: TrainingJobConfigInput, *, actor: dict) -> dict:
        snap = self.governance.get_snapshot(config.snapshot_id)
        if snap["disease"] != config.disease:
            raise HTTPException(status_code=400, detail="Snapshot disease does not match requested training disease")

        with self._lock:
            job_id = str(uuid4())
            now = datetime.now(timezone.utc).isoformat()
            job = {
                "id": job_id,
                "snapshot_id": snap["id"],
                "snapshot_version": snap["version"],
                "manifest_sha256": snap["manifest_sha256"],
                "disease": snap["disease"],
                "modality": snap["modality"],
                "status": "queued",
                "parent_model_id": config.parent_model_id,
                "configuration": config.model_dump(),
                "current_epoch": 0,
                "total_epochs": config.epochs,
                "history": [],
                "metrics": None,
                "created_at": now,
                "started_at": None,
                "completed_at": None,
                "elapsed_seconds": 0.0,
                "resource_usage": self._get_device_info(),
                "failure_reason": None,
                "artifact_dir": None,
                "candidate_model_id": None,
                "created_by": actor,
            }
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                active = conn.execute(
                    "SELECT id, status FROM image_training_jobs WHERE status IN ('queued', 'preparing_dataset', 'running', 'validating') LIMIT 1"
                ).fetchone()
                if active:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Another training job ({active['id']}, {active['status']}) is already active",
                    )
                conn.execute(
                    """INSERT INTO image_training_jobs (
                        id, snapshot_id, manifest_sha256, disease, modality, status,
                        parent_model_id, current_epoch, total_epochs, created_at,
                        started_at, completed_at, artifact_dir, document
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        job["id"], job["snapshot_id"], job["manifest_sha256"], job["disease"],
                        job["modality"], job["status"], job.get("parent_model_id"),
                        job["current_epoch"], job["total_epochs"], job["created_at"],
                        job.get("started_at"), job.get("completed_at"), job.get("artifact_dir"),
                        json.dumps(job),
                    ),
                )
            cancel_event = threading.Event()
            self._cancel_events[job_id] = cancel_event

        thread = threading.Thread(target=self._run_job, args=(job_id, cancel_event), daemon=True)
        thread.start()
        return job

    def _run_job(self, job_id: str, cancel_event: threading.Event) -> None:
        t0 = time.perf_counter()
        job = self.get_job(job_id)
        try:
            job["status"] = "preparing_dataset"
            job["started_at"] = datetime.now(timezone.utc).isoformat()
            self._save_job(job)

            if cancel_event.is_set():
                raise InterruptedError("Cancelled before dataset preparation")

            loaded = self.loader.load_snapshot_dataset(job["snapshot_id"])
            train_X, train_Y = loaded["train"]
            val_X, val_Y = loaded["validation"]
            cfg = job["configuration"]

            import torch
            import torch.nn as nn

            torch.manual_seed(cfg["seed"])
            np.random.seed(cfg["seed"])
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            model = build_image_model(cfg["architecture"]).to(device)

            # Optional fine-tuning from compatible, integrity-verified parent bundle
            if cfg.get("parent_model_id"):
                parent_dir = self._find_bundle_dir(cfg["parent_model_id"])
                if parent_dir is None:
                    raise ValueError(f"Parent model '{cfg['parent_model_id']}' not found")
                parent_manifest = json.loads((parent_dir / "manifest.json").read_text(encoding="utf-8"))
                if parent_manifest.get("model_id") != manifest_model_id(parent_manifest):
                    raise ValueError("Parent model manifest identity mismatch")
                if parent_manifest.get("disease") != job["disease"] or parent_manifest.get("architecture") != cfg["architecture"]:
                    raise ValueError("Parent model disease or architecture is incompatible")
                weight_bytes_parent = (parent_dir / "weights.pt").read_bytes()
                if hashlib.sha256(weight_bytes_parent).hexdigest() != parent_manifest.get("weights_sha256"):
                    raise ValueError("Parent model weights SHA-256 mismatch")
                parent_weights = torch.load(io.BytesIO(weight_bytes_parent), map_location="cpu", weights_only=True)
                model.load_state_dict(parent_weights, strict=True)

            optimizer = torch.optim.Adam(model.parameters(), lr=cfg["learning_rate"])
            criterion = nn.BCEWithLogitsLoss()

            job["status"] = "running"
            self._save_job(job)

            best_loss = float("inf")
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            best_epoch = 1
            stale = 0
            rng = np.random.RandomState(cfg["seed"])

            tx = torch.from_numpy(train_X)
            ty = torch.from_numpy(train_Y.astype(np.float32)).unsqueeze(1)
            vx = torch.from_numpy(val_X)
            vy = torch.from_numpy(val_Y.astype(np.float32)).unsqueeze(1)
            eval_bs = max(1, min(int(cfg["batch_size"]), 32))

            def _evaluate_batched(x_t, y_t):
                losses, probs_list = [], []
                with torch.inference_mode():
                    for start in range(0, len(x_t), eval_bs):
                        bx = x_t[start:start + eval_bs].to(device)
                        by = y_t[start:start + eval_bs].to(device)
                        logits = model(bx)
                        losses.append(float(criterion(logits, by).item()) * len(bx))
                        probs_list.append(torch.sigmoid(logits).cpu().numpy().reshape(-1))
                mean_loss = float(sum(losses) / max(1, len(x_t)))
                all_probs = np.concatenate(probs_list)
                return mean_loss, all_probs

            for epoch in range(1, cfg["epochs"] + 1):
                if cancel_event.is_set():
                    raise InterruptedError("Training cancelled by user")

                model.train()
                perm = rng.permutation(len(tx))
                epoch_losses = []
                for start in range(0, len(tx), cfg["batch_size"]):
                    if cancel_event.is_set():
                        raise InterruptedError("Training cancelled by user")
                    idx = perm[start:start + cfg["batch_size"]]
                    bx, by = tx[idx].to(device), ty[idx].to(device)
                    optimizer.zero_grad()
                    logits = model(bx)
                    loss = criterion(logits, by)
                    loss.backward()
                    optimizer.step()
                    epoch_losses.append(float(loss.item()))

                train_loss = float(np.mean(epoch_losses))
                model.eval()
                _, train_probs = _evaluate_batched(tx, ty)
                train_acc = float(((train_probs >= 0.5) == train_Y).mean())
                val_loss, val_probs = _evaluate_batched(vx, vy)
                val_acc = float(((val_probs >= 0.5) == val_Y).mean())

                job["current_epoch"] = epoch
                job["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
                job["history"].append({
                    "epoch": epoch,
                    "train_loss": round(train_loss, 6),
                    "val_loss": round(val_loss, 6),
                    "train_accuracy": round(train_acc, 4),
                    "val_accuracy": round(val_acc, 4),
                })
                self._save_job(job)

                if val_loss < best_loss:
                    best_loss = val_loss
                    best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                    best_epoch = epoch
                    stale = 0
                else:
                    stale += 1
                    if stale >= cfg["early_stopping_patience"]:
                        break

            job["status"] = "validating"
            self._save_job(job)

            if cancel_event.is_set():
                raise InterruptedError("Training cancelled during validation")

            # Re-verify snapshot validity before evaluating & publishing candidate artifacts
            if not self.governance.verify_snapshot(job["snapshot_id"])["valid"]:
                raise ValueError("Snapshot became invalid or outdated during training; candidate aborted")

            model.load_state_dict(best_state, strict=True)
            model.eval()
            _, final_probs = _evaluate_batched(vx, vy)
            final_metrics = binary_classification_metrics(val_Y, final_probs, 0.5)

            if cancel_event.is_set():
                raise InterruptedError("Training cancelled before candidate publication")

            disease_dir = self.candidates_dir / job["disease"]
            disease_dir.mkdir(parents=True, exist_ok=True)
            cand_dir = disease_dir / job_id
            staging_dir = disease_dir / f".staging-{job_id}-{uuid4().hex[:8]}"
            staging_dir.mkdir(parents=True, exist_ok=True)
            try:
                buf = io.BytesIO()
                torch.save(best_state, buf)
                weight_bytes = buf.getvalue()
                weights_sha = hashlib.sha256(weight_bytes).hexdigest()

                snap_records = self.governance.get_snapshot(job["snapshot_id"]).get("records", [])

                def _split_count(split_name: str) -> Dict[str, int]:
                    recs = [r for r in snap_records if r.get("split") == split_name]
                    pos = sum(1 for r in recs if int(r.get("reference_label", -1)) == 1)
                    neg = sum(1 for r in recs if int(r.get("reference_label", -1)) == 0)
                    pats = {
                        r.get("patient_key") or r.get("patient_ref") or r.get("patient_id") or r.get("id")
                        for r in recs
                    }
                    return {
                        "images": len(recs),
                        "patients": len(pats),
                        "positive": pos,
                        "negative": neg,
                    }

                split_counts = {
                    "train": _split_count("train"),
                    "validation": _split_count("validation"),
                    "test": _split_count("test"),
                }

                manifest = {
                    "format_version": 1,
                    "architecture": cfg["architecture"],
                    "disease": job["disease"],
                    "preprocessing": PREPROCESSING,
                    "threshold": 0.5,
                    "weights_file": "weights.pt",
                    "weights_sha256": weights_sha,
                    "clinical_use": False,
                    "calibrated": False,
                    "purpose": "research_only",
                    "fixture_only": False,
                    "positive_class": "reference_label_1",
                    "parent_model_id": job.get("parent_model_id"),
                    "training_job_id": job_id,
                    "training": {
                        "data_source": "reviewed_real_image_annotations",
                        "snapshot_id": job["snapshot_id"],
                        "snapshot_version": job["snapshot_version"],
                        "annotation_manifest_sha256": job["manifest_sha256"],
                        "checkpoint_selection": "minimum_validation_log_loss",
                        "threshold_policy": "fixed",
                        "selected_epoch": best_epoch,
                        "epochs_requested": cfg["epochs"],
                        "split_counts": split_counts,
                    },
                }
                manifest["model_id"] = manifest_model_id(manifest)

                _atomic_write_bytes(staging_dir / "weights.pt", weight_bytes)
                hist_raw = _atomic_write_json(staging_dir / "training_history.json", job["history"])
                cfg_raw = _atomic_write_json(staging_dir / "configuration.json", cfg)
                prov_raw = _atomic_write_json(staging_dir / "dataset_provenance.json", loaded["provenance"])
                man_raw = _atomic_write_json(staging_dir / "manifest.json", manifest)

                # Verify the staged bundle actually loads through the production runtime loader.
                from PIL import Image
                from src.image_model import ResearchImageModel
                _loaded_check = ResearchImageModel.load(staging_dir)
                if _loaded_check.model_id != manifest["model_id"]:
                    raise ValueError("Staged candidate model_id mismatch during runtime load verification")
                _smoke_buf = io.BytesIO()
                Image.fromarray(np.full((32, 32), 128, dtype=np.uint8), mode="L").save(_smoke_buf, format="PNG")
                _smoke_score = float(_loaded_check.predict(_smoke_buf.getvalue()))
                if not np.isfinite(_smoke_score) or not 0.0 <= _smoke_score <= 1.0:
                    raise ValueError(f"Staged candidate smoke test produced invalid score: {_smoke_score}")

                integrity = {
                    "weights.pt": weights_sha,
                    "manifest.json": hashlib.sha256(man_raw).hexdigest(),
                    "training_history.json": hashlib.sha256(hist_raw).hexdigest(),
                    "configuration.json": hashlib.sha256(cfg_raw).hexdigest(),
                    "dataset_provenance.json": hashlib.sha256(prov_raw).hexdigest(),
                }
                _atomic_write_json(staging_dir / "integrity.json", integrity)

                # Final pre-publication check for cancellation and snapshot/authorization validity
                if cancel_event.is_set():
                    raise InterruptedError("Training cancelled before atomic candidate publication")
                if not self.governance.verify_snapshot(job["snapshot_id"])["valid"]:
                    raise ValueError("Snapshot became invalid or outdated before candidate publication")

                os.replace(staging_dir, cand_dir)
            except BaseException:
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
                raise

            job["status"] = "completed"
            job["completed_at"] = datetime.now(timezone.utc).isoformat()
            job["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
            job["metrics"] = {**final_metrics, "best_epoch": best_epoch, "best_val_loss": round(best_loss, 6)}
            job["artifact_dir"] = str(cand_dir)
            job["candidate_model_id"] = manifest["model_id"]
            self._save_job(job)

        except InterruptedError as exc:
            job["status"] = "cancelled"
            job["completed_at"] = datetime.now(timezone.utc).isoformat()
            job["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
            job["failure_reason"] = str(exc)
            self._save_job(job)
        except Exception as exc:
            job["status"] = "failed"
            job["completed_at"] = datetime.now(timezone.utc).isoformat()
            job["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
            job["failure_reason"] = str(exc)
            self._save_job(job)
        finally:
            self._cancel_events.pop(job_id, None)

    def _find_bundle_dir(self, model_id: str) -> Optional[Path]:
        root_art = Path(__file__).resolve().parents[1] / "artifacts"
        for candidate in [root_art / "pneumonia-public-v2", *self.candidates_dir.glob("*/*")]:
            m_file = candidate / "manifest.json"
            if m_file.is_file():
                try:
                    data = json.loads(m_file.read_text(encoding="utf-8"))
                    if data.get("model_id") == model_id:
                        return candidate
                except Exception:
                    continue
        return None

    def cancel_job(self, job_id: str) -> dict:
        job = self.get_job(job_id)
        if job["status"] not in ACTIVE_JOB_STATUSES:
            raise HTTPException(status_code=409, detail=f"Job is '{job['status']}' and cannot be cancelled")
        ev = self._cancel_events.get(job_id)
        if ev:
            ev.set()
        return {"job_id": job_id, "cancellation_requested": True}

    def list_jobs(self, limit: int = 50) -> dict:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT document FROM image_training_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        items = [json.loads(r["document"]) for r in rows]
        return {"items": items, "total": len(items)}

    def get_job(self, job_id: str) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT document FROM image_training_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Training job not found")
        return json.loads(row["document"])

    def get_artifacts(self, job_id: str) -> dict:
        job = self.get_job(job_id)
        if not job.get("artifact_dir"):
            raise HTTPException(status_code=404, detail="No candidate artifacts produced for this job")
        cand_dir = Path(job["artifact_dir"])
        integrity_path = cand_dir / "integrity.json"
        if not integrity_path.is_file():
            raise HTTPException(status_code=404, detail="Candidate integrity manifest missing")
        integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
        expected_files = {"weights.pt", "manifest.json", "training_history.json", "configuration.json", "dataset_provenance.json"}
        files_ok = (set(integrity.keys()) == expected_files) and all(
            (cand_dir / fname).is_file() and hashlib.sha256((cand_dir / fname).read_bytes()).hexdigest() == expected
            for fname, expected in integrity.items()
        )
        manifest_ok = False
        if (cand_dir / "manifest.json").is_file():
            try:
                man = json.loads((cand_dir / "manifest.json").read_text(encoding="utf-8"))
                manifest_ok = (
                    man.get("model_id") == manifest_model_id(man)
                    and man.get("weights_sha256") == integrity.get("weights.pt")
                )
            except Exception:
                manifest_ok = False
        verified = files_ok and manifest_ok
        return {
            "job_id": job_id,
            "candidate_model_id": job.get("candidate_model_id"),
            "artifact_dir": str(cand_dir),
            "integrity_verified": verified,
            "files": integrity,
        }

    def summary(self) -> dict:
        with self.connect() as conn:
            rows = conn.execute("SELECT status, document FROM image_training_jobs ORDER BY created_at DESC").fetchall()
        active = next((json.loads(r["document"]) for r in rows if r["status"] in ACTIVE_JOB_STATUSES), None)
        latest_completed = next((json.loads(r["document"]) for r in rows if r["status"] == "completed"), None)
        last_failed = next((json.loads(r["document"]) for r in rows if r["status"] == "failed"), None)
        cand_count = sum(1 for r in rows if r["status"] == "completed")
        return {
            "engine_available": True,
            "dataset_loader_ready": True,
            "active_job": active["id"] if active else None,
            "active_job_status": active["status"] if active else None,
            "pending_jobs": sum(1 for r in rows if r["status"] == "queued"),
            "latest_completed_job": latest_completed["id"] if latest_completed else None,
            "candidate_model_count": cand_count,
            "last_training_failure": last_failed.get("failure_reason") if last_failed else None,
            "device": self._get_device_info()["device"],
        }


@lru_cache(maxsize=8)
def _cached_training_manager(db_path: str, storage_dir: str, cand_dir: str) -> ImageTrainingManager:
    return ImageTrainingManager(get_governance_store(), cand_dir)


def get_training_manager() -> ImageTrainingManager:
    gov = get_governance_store()
    default_cand = Path(__file__).resolve().parents[1] / "artifacts" / "candidates"
    cand_dir = Path(os.environ.get("BLOCKMED_CANDIDATES_DIR", default_cand)).resolve()
    return _cached_training_manager(str(gov.db_path), str(gov.storage_dir), str(cand_dir))


def create_training_router(manager: Optional[ImageTrainingManager] = None) -> APIRouter:
    api = APIRouter(prefix="/api/training", tags=["Research image training"])

    def mgr() -> ImageTrainingManager:
        return manager if manager is not None else get_training_manager()

    @api.get("/readiness")
    def training_readiness(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        m = mgr()
        gov_summary = m.governance.health_summary()
        snaps = m.governance.list_snapshots()["items"]
        return {
            "governance": gov_summary,
            "snapshots": snaps,
            "supported_diseases": sorted(SUPPORTED_TRAINING_DISEASES),
            "supported_architectures": [SPATIAL_ARCHITECTURE, ARCHITECTURE],
            "training_summary": m.summary(),
        }

    @api.post("/jobs", status_code=202)
    def create_training_job(body: TrainingJobConfigInput, request: Request):
        principal = require_roles(request, "admin", "researcher")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return mgr().start_job(body, actor=actor)

    @api.get("/jobs")
    def list_training_jobs(request: Request, limit: int = Query(50, ge=1, le=200)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().list_jobs(limit=limit)

    @api.get("/jobs/{job_id}")
    def get_training_job(job_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().get_job(job_id)

    @api.post("/jobs/{job_id}/cancel")
    def cancel_training_job(job_id: str, request: Request):
        require_roles(request, "admin", "researcher")
        return mgr().cancel_job(job_id)

    @api.get("/jobs/{job_id}/metrics")
    def get_training_job_metrics(job_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        job = mgr().get_job(job_id)
        return {
            "job_id": job_id,
            "status": job["status"],
            "current_epoch": job["current_epoch"],
            "total_epochs": job["total_epochs"],
            "history": job["history"],
            "metrics": job["metrics"],
        }

    @api.get("/jobs/{job_id}/artifacts")
    def get_training_job_artifacts(job_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().get_artifacts(job_id)

    return api


router = create_training_router()
