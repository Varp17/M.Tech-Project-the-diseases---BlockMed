"""Phase 7.2: Automatic Training Scheduler and Continuous Learning Engine.

Monitors governed research image contributions, tracks new/corrected/withdrawn
records since the last successful training run, checks resource availability,
creates immutable dataset snapshots, and submits training jobs to
ImageTrainingManager without touching the active inference model or synthetic daemon.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any, Dict, List, Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from src.auth import require_roles
from src.dataset_governance import DatasetGovernanceStore, SnapshotCreateInput, get_governance_store
from src.image_training import (
    ACTIVE_JOB_STATUSES,
    SUPPORTED_TRAINING_DISEASES,
    ImageTrainingManager,
    TrainingJobConfigInput,
    get_training_manager,
)


TRIGGER_MODES = ("manual", "threshold", "daily", "weekly", "threshold_and_window")


class SchedulerConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    enabled: Optional[bool] = None
    trigger_mode: Literal["manual", "threshold", "daily", "weekly", "threshold_and_window"] = "threshold"
    new_image_threshold: int = Field(default=50, ge=1, le=10000)
    check_interval_minutes: int = Field(default=15, ge=1, le=1440)
    min_hours_between_jobs: float = Field(default=24.0, ge=0.0, le=720.0)
    max_concurrent_jobs: int = Field(default=1, ge=1, le=1)
    max_retries: int = Field(default=2, ge=0, le=10)
    disease: Literal["pneumonia"] = "pneumonia"
    auto_activate: Literal[False] = False
    window_hour_utc: int = Field(default=2, ge=0, le=23)
    window_weekday: int = Field(default=0, ge=0, le=6)
    min_free_disk_mb: int = Field(default=256, ge=64, le=102400)
    min_free_ram_mb: int = Field(default=256, ge=64, le=102400)
    epochs: int = Field(default=4, ge=1, le=50)
    batch_size: int = Field(default=16, ge=2, le=128)
    learning_rate: float = Field(default=1e-3, ge=1e-5, le=0.1)


def _available_ram_mb() -> Optional[float]:
    if os.name == "nt":
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullAvailPhys / (1024 * 1024), 1)
        except Exception:
            return None
    else:
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemAvailable:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 1)
    return None


class AutomaticTrainingScheduler:
    """Persistent, resource-aware automatic training scheduler for governed image datasets."""

    def __init__(
        self,
        governance: DatasetGovernanceStore,
        training_manager: ImageTrainingManager,
        *,
        evaluator: Optional[Any] = None,
        registry: Optional[Any] = None,
        active_engine: Optional[Any] = None,
    ):
        self.governance = governance
        self.training_manager = training_manager
        self.evaluator = evaluator
        self.registry = registry
        self.active_engine = active_engine
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._migrate()
        self._recover_on_startup()

    @contextmanager
    def connect(self):
        with self.governance.connect() as conn:
            yield conn

    def _default_config(self) -> dict:
        return {
            "enabled": False,
            "trigger_mode": "threshold",
            "new_image_threshold": 50,
            "check_interval_minutes": 15,
            "min_hours_between_jobs": 24.0,
            "max_concurrent_jobs": 1,
            "max_retries": 2,
            "disease": "pneumonia",
            "auto_activate": False,
            "window_hour_utc": 2,
            "window_weekday": 0,
            "min_free_disk_mb": 256,
            "min_free_ram_mb": 256,
            "epochs": 4,
            "batch_size": 16,
            "learning_rate": 0.001,
        }

    def _migrate(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS training_scheduler_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS training_scheduler_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS training_scheduler_decisions (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    dry_run INTEGER NOT NULL DEFAULT 0,
                    snapshot_id TEXT,
                    job_id TEXT,
                    dataset_fingerprint TEXT,
                    details_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sched_decisions_ts ON training_scheduler_decisions(timestamp);
                CREATE TABLE IF NOT EXISTS trained_record_fingerprints (
                    intake_id TEXT PRIMARY KEY,
                    revision INTEGER NOT NULL,
                    reference_label INTEGER NOT NULL,
                    image_sha256 TEXT NOT NULL,
                    split TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    trained_at TEXT NOT NULL
                );
            """)
            if not conn.execute("SELECT 1 FROM training_scheduler_config WHERE id = 1").fetchone():
                conn.execute(
                    "INSERT INTO training_scheduler_config (id, config_json, updated_at) VALUES (1, ?, ?)",
                    (json.dumps(self._default_config()), now),
                )
            if not conn.execute("SELECT 1 FROM training_scheduler_state WHERE id = 1").fetchone():
                init_state = {
                    "last_check_at": None,
                    "last_heartbeat_at": None,
                    "last_successful_training_at": None,
                    "last_successful_job_id": None,
                    "last_successful_candidate_id": None,
                    "last_dataset_fingerprint": None,
                    "next_scheduled_check_at": None,
                    "consecutive_failures": 0,
                    "last_failure_reason": None,
                    "pending_job_id": None,
                    "last_decision": "Disabled (waiting for administrator activation)",
                }
                conn.execute(
                    "INSERT INTO training_scheduler_state (id, state_json, updated_at) VALUES (1, ?, ?)",
                    (json.dumps(init_state), now),
                )

    def _recover_on_startup(self) -> None:
        state = self._get_state()
        pending_id = state.get("pending_job_id")
        if pending_id:
            try:
                job = self.training_manager.get_job(pending_id)
                if job["status"] in ("completed", "failed", "cancelled", "interrupted"):
                    self._reconcile_job_outcome(job)
            except HTTPException:
                state["pending_job_id"] = None
                self._save_state(state)

    def get_config(self) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT config_json FROM training_scheduler_config WHERE id = 1").fetchone()
        return json.loads(row["config_json"]) if row else self._default_config()

    def update_config(self, body: SchedulerConfigInput, *, actor: Optional[dict] = None) -> dict:
        with self._lock:
            current = self.get_config()
            updates = body.model_dump(exclude_none=True)
            updates["auto_activate"] = False
            merged = {**current, **updates}
            now = datetime.now(timezone.utc).isoformat()
            with self.connect() as conn:
                conn.execute(
                    "UPDATE training_scheduler_config SET config_json = ?, updated_at = ? WHERE id = 1",
                    (json.dumps(merged), now),
                )
            self._record_decision(
                "config_updated",
                f"Scheduler configuration updated by {actor.get('username') if actor else 'system'}",
                dry_run=False,
                details={"config": merged},
            )
            return merged

    def _get_state(self) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT state_json FROM training_scheduler_state WHERE id = 1").fetchone()
        return json.loads(row["state_json"])

    def _save_state(self, state: dict) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute(
                "UPDATE training_scheduler_state SET state_json = ?, updated_at = ? WHERE id = 1",
                (json.dumps(state), now),
            )

    def _record_decision(
        self,
        decision: str,
        reason: str,
        *,
        dry_run: bool = False,
        snapshot_id: Optional[str] = None,
        job_id: Optional[str] = None,
        dataset_fingerprint: Optional[str] = None,
        details: Optional[dict] = None,
    ) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        entry = {
            "id": str(uuid4()),
            "timestamp": now,
            "decision": decision,
            "reason": reason,
            "dry_run": dry_run,
            "snapshot_id": snapshot_id,
            "job_id": job_id,
            "dataset_fingerprint": dataset_fingerprint,
            "details": details or {},
        }
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO training_scheduler_decisions (
                    id, timestamp, decision, reason, dry_run, snapshot_id, job_id, dataset_fingerprint, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry["id"], now, decision, reason, int(dry_run),
                    snapshot_id, job_id, dataset_fingerprint, json.dumps(entry["details"]),
                ),
            )
        return entry

    def check_resources(self, cfg: dict) -> dict:
        usage = shutil.disk_usage(self.training_manager.candidates_dir)
        free_disk_mb = round(usage.free / (1024 * 1024), 1)
        free_ram_mb = _available_ram_mb()
        warnings_list = []
        if free_disk_mb < cfg["min_free_disk_mb"]:
            warnings_list.append(f"Low disk space: {free_disk_mb} MiB free < {cfg['min_free_disk_mb']} MiB required")
        if free_ram_mb is not None and free_ram_mb < cfg["min_free_ram_mb"]:
            warnings_list.append(f"Low available RAM: {free_ram_mb} MiB free < {cfg['min_free_ram_mb']} MiB required")
        return {
            "sufficient": len(warnings_list) == 0,
            "free_disk_mb": free_disk_mb,
            "free_ram_mb": free_ram_mb,
            "warnings": warnings_list,
        }

    def evaluate_readiness(self, cfg: Optional[dict] = None) -> dict:
        cfg = cfg or self.get_config()
        state = self._get_state()
        disease = cfg["disease"]
        reasons: List[str] = []

        if disease not in SUPPORTED_TRAINING_DISEASES:
            reasons.append(f"Disease '{disease}' is not supported for automated training")

        gov_summary = self.governance.health_summary()
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT document FROM image_intake WHERE disease = ? ORDER BY submitted_at ASC",
                (disease,),
            ).fetchall()
            trained_rows = conn.execute("SELECT * FROM trained_record_fingerprints").fetchall()
            active_job = conn.execute(
                "SELECT id, status FROM image_training_jobs WHERE status IN ('queued', 'preparing_dataset', 'running', 'validating') LIMIT 1"
            ).fetchone()

        trained_map = {r["intake_id"]: dict(r) for r in trained_rows}

        eligible_train: List[dict] = []
        eligible_val: List[dict] = []
        newly_approved = 0
        corrected_labels = 0
        previously_trained_unchanged = 0
        pending_review = 0
        excluded_records = 0

        with self.connect() as conn:
            for r in rows:
                rec = json.loads(r["document"])
                status = rec.get("review_status")
                if status in ("pending_review", "under_review", "revision_required"):
                    pending_review += 1
                    continue
                if status in ("rejected", "withdrawn"):
                    excluded_records += 1
                    continue

                elig = self.governance.evaluate_training_eligibility(rec, conn=conn)
                sp = rec.get("split")
                if sp == "train":
                    if not elig["eligible"]:
                        excluded_records += 1
                        continue
                    eligible_train.append(rec)
                    prev = trained_map.get(rec["id"])
                    if prev is None:
                        newly_approved += 1
                    elif prev["revision"] != rec["revision"] or prev["reference_label"] != rec["reference_label"]:
                        corrected_labels += 1
                    else:
                        previously_trained_unchanged += 1
                elif sp == "validation":
                    non_train_ok = all(v for k, v in elig["checks"].items() if k != "training_partition")
                    if non_train_ok:
                        eligible_val.append(rec)
                    else:
                        excluded_records += 1

        withdrawn_or_revoked = 0
        current_ids = {rec["id"] for rec in eligible_train}
        for tid in trained_map:
            if tid not in current_ids:
                withdrawn_or_revoked += 1

        fp_payload = [
            {
                "id": rec["id"],
                "rev": rec["revision"],
                "label": rec["reference_label"],
                "split": rec["split"],
                "sha": rec["image_sha256"],
            }
            for rec in sorted(eligible_train + eligible_val, key=lambda x: x["id"])
        ]
        dataset_fingerprint = hashlib.sha256(
            json.dumps(fp_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        new_or_changed_count = newly_approved + corrected_labels
        train_classes = {rec["reference_label"] for rec in eligible_train}

        if len(eligible_train) < 2 or train_classes != {0, 1}:
            reasons.append("Training partition requires approved, authorized images from both classes (0 and 1)")
        if len(eligible_val) < 1:
            reasons.append("Separate eligible validation partition requires at least 1 approved, authorized image")
        if active_job:
            reasons.append(f"Training job {active_job['id']} is currently {active_job['status']}")
        if state.get("consecutive_failures", 0) >= cfg["max_retries"] and state.get("last_dataset_fingerprint") == dataset_fingerprint:
            reasons.append(f"Retry limit ({cfg['max_retries']}) reached for current dataset state")
        if state.get("last_dataset_fingerprint") == dataset_fingerprint and new_or_changed_count == 0:
            reasons.append("Dataset is unchanged since the last successful training run")

        # Trigger mode checks
        mode = cfg["trigger_mode"]
        if mode == "manual":
            reasons.append("Trigger mode is set to 'manual'")
        if mode in ("threshold", "threshold_and_window"):
            if new_or_changed_count < cfg["new_image_threshold"]:
                reasons.append(
                    f"Waiting for {cfg['new_image_threshold'] - new_or_changed_count} additional newly approved/corrected image(s) "
                    f"({new_or_changed_count}/{cfg['new_image_threshold']})"
                )
        if mode in ("daily", "weekly", "threshold_and_window"):
            now_utc = datetime.now(timezone.utc)
            if now_utc.hour != cfg["window_hour_utc"]:
                reasons.append(f"Outside scheduled UTC hour window ({cfg['window_hour_utc']:02d}:00 UTC)")
            if mode == "weekly" and now_utc.weekday() != cfg["window_weekday"]:
                reasons.append(f"Outside scheduled weekday ({cfg['window_weekday']})")

        last_success_at = state.get("last_successful_training_at")
        if last_success_at and cfg["min_hours_between_jobs"] > 0:
            elapsed_hours = (datetime.now(timezone.utc) - datetime.fromisoformat(last_success_at)).total_seconds() / 3600.0
            if elapsed_hours < cfg["min_hours_between_jobs"]:
                reasons.append(f"Minimum interval between jobs ({cfg['min_hours_between_jobs']}h) not yet elapsed")

        resources = self.check_resources(cfg)
        if not resources["sufficient"]:
            reasons.extend(resources["warnings"])

        ready = len(reasons) == 0
        return {
            "ready": ready,
            "blocking_reasons": reasons,
            "disease": disease,
            "trigger_mode": mode,
            "threshold": cfg["new_image_threshold"],
            "new_approved_images": new_or_changed_count,
            "newly_approved": newly_approved,
            "corrected_labels": corrected_labels,
            "withdrawn_or_revoked": withdrawn_or_revoked,
            "previously_trained_unchanged": previously_trained_unchanged,
            "approved_training_images": len(eligible_train),
            "validation_images": len(eligible_val),
            "pending_review": pending_review,
            "excluded_records": excluded_records,
            "dataset_fingerprint": dataset_fingerprint,
            "resources": resources,
            "governance_integrity_failures": gov_summary["integrity_failures"],
        }

    def _reconcile_job_outcome(self, job: dict) -> None:
        state = self._get_state()
        if job["status"] == "completed":
            snap = self.governance.get_snapshot(job["snapshot_id"])
            now = datetime.now(timezone.utc).isoformat()
            with self.connect() as conn:
                for entry in snap["records"]:
                    conn.execute(
                        """INSERT INTO trained_record_fingerprints (
                            intake_id, revision, reference_label, image_sha256, split, job_id, snapshot_id, trained_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(intake_id) DO UPDATE SET
                            revision=excluded.revision, reference_label=excluded.reference_label,
                            image_sha256=excluded.image_sha256, split=excluded.split,
                            job_id=excluded.job_id, snapshot_id=excluded.snapshot_id, trained_at=excluded.trained_at""",
                        (
                            entry["id"], entry["revision"], entry["reference_label"],
                            entry["image_sha256"], entry["split"], job["id"], snap["id"], now,
                        ),
                    )
            state["last_successful_training_at"] = job.get("completed_at") or now
            state["last_successful_job_id"] = job["id"]
            state["last_successful_candidate_id"] = job.get("candidate_model_id")
            state["consecutive_failures"] = 0
            state["last_failure_reason"] = None
            state["pending_job_id"] = None
            state["last_decision"] = f"Completed automatic training job {job['id'][:8]}"
            self._save_state(state)
            self._record_decision(
                "training_completed",
                f"Candidate {job.get('candidate_model_id')} generated",
                snapshot_id=job["snapshot_id"],
                job_id=job["id"],
            )
            try:
                from src.model_evaluation import EvaluationRunInput, ModelEvaluator, get_model_evaluator
                ev = self.evaluator
                if ev is None:
                    default_ev = get_model_evaluator()
                    ev = (
                        default_ev
                        if str(default_ev.db_path) == str(self.governance.db_path)
                        else ModelEvaluator(self.governance, self.training_manager, active_engine=self.active_engine)
                    )
                ev.evaluate_candidate(EvaluationRunInput(job_id=job["id"], snapshot_id=job["snapshot_id"]))
            except Exception as exc:
                self._record_decision(
                    "evaluation_failed",
                    f"Post-training evaluation failed for job {job['id'][:8]}: {exc}",
                    snapshot_id=job["snapshot_id"],
                    job_id=job["id"],
                )
            try:
                from src.model_evaluation import ModelEvaluator, get_model_evaluator
                from src.model_registry import ModelRegistry, RegistryRegisterInput, get_model_registry
                reg = self.registry
                if reg is None:
                    default_reg = get_model_registry()
                    if str(default_reg.db_path) == str(self.governance.db_path):
                        reg = default_reg
                    else:
                        ev = self.evaluator or ModelEvaluator(self.governance, self.training_manager, active_engine=self.active_engine)
                        reg = ModelRegistry(self.governance, self.training_manager, ev)
                reg.register_candidate(
                    RegistryRegisterInput(
                        job_id=job["id"],
                        version=f"auto-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
                    ),
                    actor={"username": "auto-scheduler", "role": "system"},
                )
            except Exception as exc:
                self._record_decision(
                    "registration_failed",
                    f"Automatic candidate registration failed for job {job['id'][:8]}: {exc}",
                    snapshot_id=job["snapshot_id"],
                    job_id=job["id"],
                )
        elif job["status"] in ("failed", "cancelled", "interrupted"):
            state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
            state["last_failure_reason"] = job.get("failure_reason") or f"Job ended with status {job['status']}"
            state["pending_job_id"] = None
            state["last_decision"] = f"Job {job['id'][:8]} {job['status']}"
            self._save_state(state)
            self._record_decision(
                f"training_{job['status']}",
                state["last_failure_reason"],
                snapshot_id=job["snapshot_id"],
                job_id=job["id"],
            )

    def run_check(self, *, dry_run: bool = False, actor: Optional[dict] = None, trigger_source: str = "manual") -> dict:
        with self._lock:
            cfg = self.get_config()
            state = self._get_state()
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()

            # Reconcile any previously launched pending job
            if state.get("pending_job_id"):
                try:
                    pjob = self.training_manager.get_job(state["pending_job_id"])
                    if pjob["status"] not in ACTIVE_JOB_STATUSES:
                        self._reconcile_job_outcome(pjob)
                        state = self._get_state()
                except HTTPException:
                    state["pending_job_id"] = None

            readiness = self.evaluate_readiness(cfg)
            state["last_check_at"] = now_iso
            state["last_heartbeat_at"] = now_iso
            state["next_scheduled_check_at"] = (now_dt + timedelta(minutes=float(cfg["check_interval_minutes"]))).isoformat()

            if not dry_run and not cfg.get("enabled"):
                reason = "Automatic scheduler is disabled"
                state["last_decision"] = reason
                self._save_state(state)
                decision = self._record_decision(
                    "deferred",
                    reason,
                    dry_run=False,
                    dataset_fingerprint=readiness["dataset_fingerprint"],
                    details={"readiness": readiness, "trigger_source": trigger_source},
                )
                return {"triggered": False, "dry_run": False, "readiness": readiness, "decision": decision}

            if not readiness["ready"]:
                reason = "; ".join(readiness["blocking_reasons"])
                state["last_decision"] = reason
                self._save_state(state)
                decision = self._record_decision(
                    "deferred",
                    reason,
                    dry_run=dry_run,
                    dataset_fingerprint=readiness["dataset_fingerprint"],
                    details={"readiness": readiness, "trigger_source": trigger_source},
                )
                return {"triggered": False, "dry_run": dry_run, "readiness": readiness, "decision": decision}

            if dry_run:
                reason = "Dry-run: all readiness checks passed; snapshot and training skipped"
                decision = self._record_decision(
                    "dry_run_ready",
                    reason,
                    dry_run=True,
                    dataset_fingerprint=readiness["dataset_fingerprint"],
                    details={"readiness": readiness, "trigger_source": "dry_run"},
                )
                self._save_state(state)
                return {"triggered": False, "dry_run": True, "readiness": readiness, "decision": decision}

            # Prepare immutable snapshot and launch training
            snap_version = f"auto-{cfg['disease']}-{now_dt.strftime('%Y%m%d-%H%M%S')}"
            sys_actor = actor or {"id": "scheduler", "username": "auto-scheduler", "role": "admin", "authenticated": True}
            try:
                snap = self.governance.create_snapshot(
                    SnapshotCreateInput(
                        version=snap_version,
                        disease=cfg["disease"],
                        modality="pulmonary",
                        description="Automated continuous learning snapshot",
                    ),
                    actor=sys_actor,
                )
                ver = self.governance.verify_snapshot(snap["id"])
                if not ver["valid"]:
                    raise ValueError("Newly created snapshot failed verification")

                job_cfg = TrainingJobConfigInput(
                    snapshot_id=snap["id"],
                    disease=cfg["disease"],
                    epochs=cfg["epochs"],
                    batch_size=cfg["batch_size"],
                    learning_rate=cfg["learning_rate"],
                )
                job = self.training_manager.start_job(job_cfg, actor=sys_actor)
                state["pending_job_id"] = job["id"]
                state["last_dataset_fingerprint"] = readiness["dataset_fingerprint"]
                state["last_trigger_source"] = trigger_source
                if trigger_source == "automatic":
                    state["last_automatic_trigger_at"] = now_iso
                state["last_decision"] = f"Started {trigger_source} training job {job['id'][:8]} on snapshot {snap['version']}"
                self._save_state(state)
                decision = self._record_decision(
                    "training_started",
                    state["last_decision"],
                    dry_run=False,
                    snapshot_id=snap["id"],
                    job_id=job["id"],
                    dataset_fingerprint=readiness["dataset_fingerprint"],
                    details={"trigger_source": trigger_source},
                )
                return {"triggered": True, "dry_run": False, "snapshot": snap, "job": job, "readiness": readiness, "decision": decision}
            except Exception as exc:
                state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
                state["last_failure_reason"] = str(exc)
                state["last_decision"] = f"Automatic trigger failed: {exc}"
                self._save_state(state)
                decision = self._record_decision(
                    "trigger_failed",
                    str(exc),
                    dry_run=False,
                    dataset_fingerprint=readiness["dataset_fingerprint"],
                )
                return {"triggered": False, "dry_run": False, "error": str(exc), "readiness": readiness, "decision": decision}

    def resume_if_enabled(self) -> dict:
        with self._lock:
            cfg = self.get_config()
            if cfg.get("enabled") and (self._thread is None or not self._thread.is_alive()):
                self._stop_event.clear()
                self._thread = threading.Thread(target=self._loop, daemon=True, name="blockmed-auto-scheduler")
                self._thread.start()
            return self.status()

    def enable(self, *, actor: Optional[dict] = None) -> dict:
        with self._lock:
            cfg = self.update_config(SchedulerConfigInput(**{**self.get_config(), "enabled": True}), actor=actor)
            if self._thread is None or not self._thread.is_alive():
                self._stop_event.clear()
                self._thread = threading.Thread(target=self._loop, daemon=True, name="blockmed-auto-scheduler")
                self._thread.start()
            return self.status()

    def disable(self, *, actor: Optional[dict] = None) -> dict:
        with self._lock:
            self.update_config(SchedulerConfigInput(**{**self.get_config(), "enabled": False}), actor=actor)
            self._stop_event.set()
            return self.status()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            cfg = self.get_config()
            if not cfg.get("enabled"):
                break
            try:
                self.run_check(dry_run=False, trigger_source="automatic")
            except Exception as exc:
                state = self._get_state()
                state["last_failure_reason"] = str(exc)
                self._save_state(state)
            wait_sec = max(1, int(float(cfg.get("check_interval_minutes", 15)) * 60))
            self._stop_event.wait(timeout=wait_sec)

    def status(self) -> dict:
        cfg = self.get_config()
        state = self._get_state()
        if state.get("pending_job_id"):
            try:
                pjob = self.training_manager.get_job(state["pending_job_id"])
                if pjob["status"] not in ACTIVE_JOB_STATUSES:
                    self._reconcile_job_outcome(pjob)
                    state = self._get_state()
            except HTTPException:
                pass
        readiness = self.evaluate_readiness(cfg)
        running_thread = self._thread is not None and self._thread.is_alive()
        heartbeat_stale = False
        if cfg["enabled"] and state.get("last_heartbeat_at"):
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(state["last_heartbeat_at"])).total_seconds()
            heartbeat_stale = age > max(120, cfg["check_interval_minutes"] * 120)

        if not cfg["enabled"]:
            sched_state = "disabled"
        elif state.get("pending_job_id"):
            sched_state = "running"
        elif state.get("consecutive_failures", 0) >= cfg["max_retries"]:
            sched_state = "failed"
        elif running_thread:
            sched_state = "monitoring"
        else:
            sched_state = "stopped"

        return {
            "scheduler_state": sched_state,
            "enabled": cfg["enabled"],
            "thread_alive": running_thread,
            "heartbeat_stale": heartbeat_stale,
            "config": cfg,
            "state": state,
            "readiness": readiness,
        }

    def history(self, limit: int = 50) -> dict:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM training_scheduler_decisions ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "timestamp": r["timestamp"],
                "decision": r["decision"],
                "reason": r["reason"],
                "dry_run": bool(r["dry_run"]),
                "snapshot_id": r["snapshot_id"],
                "job_id": r["job_id"],
                "dataset_fingerprint": r["dataset_fingerprint"],
                "details": json.loads(r["details_json"]),
            }
            for r in rows
        ]
        return {"items": items, "total": len(items)}


@lru_cache(maxsize=4)
def _cached_scheduler(db_path: str) -> AutomaticTrainingScheduler:
    return AutomaticTrainingScheduler(get_governance_store(), get_training_manager())


def get_training_scheduler() -> AutomaticTrainingScheduler:
    gov = get_governance_store()
    return _cached_scheduler(str(gov.db_path))


def create_scheduler_router(scheduler: Optional[AutomaticTrainingScheduler] = None) -> APIRouter:
    api = APIRouter(prefix="/api/scheduler", tags=["Automatic training scheduler"])

    def sched() -> AutomaticTrainingScheduler:
        return scheduler if scheduler is not None else get_training_scheduler()

    @api.get("/status")
    def scheduler_status(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return sched().status()

    @api.get("/config")
    def get_scheduler_config(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return sched().get_config()

    @api.put("/config")
    def update_scheduler_config(body: SchedulerConfigInput, request: Request):
        principal = require_roles(request, "admin")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return sched().update_config(body, actor=actor)

    @api.post("/enable")
    def enable_scheduler(request: Request):
        principal = require_roles(request, "admin")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return sched().enable(actor=actor)

    @api.post("/disable")
    def disable_scheduler(request: Request):
        principal = require_roles(request, "admin")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return sched().disable(actor=actor)

    @api.post("/check")
    def trigger_scheduler_check(request: Request):
        principal = require_roles(request, "admin")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return sched().run_check(dry_run=False, actor=actor, trigger_source="manual")

    @api.post("/dry-run")
    def trigger_scheduler_dry_run(request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return sched().run_check(dry_run=True, actor=actor, trigger_source="dry_run")

    @api.get("/history")
    def scheduler_history(request: Request, limit: int = Query(50, ge=1, le=200)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return sched().history(limit=limit)

    @api.get("/readiness")
    def scheduler_readiness(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return sched().evaluate_readiness()

    return api


router = create_scheduler_router()
