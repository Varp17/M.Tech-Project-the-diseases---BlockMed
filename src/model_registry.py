"""Phase 7.4: Model Registry, Version Management, and Approval Governance.

Note: This module manages versioning, lineage, integrity verification, and approval
governance for candidate models. It NEVER automatically activates or replaces the
active inference model (deferred to Phase 7.5).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from src.auth import require_roles
from src.dataset_governance import DatasetGovernanceStore, get_governance_store
from src.image_training import ImageTrainingManager, get_training_manager
from src.model_evaluation import ModelEvaluator, get_model_evaluator

ELIGIBLE_DECISIONS = {"IMPROVED", "COMPARABLE"}


class RegistryRegisterInput(BaseModel):
    job_id: str = Field(..., min_length=4, max_length=128)
    version: str = Field(..., min_length=1, max_length=64)
    parent_model_id: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=1000)


class RegistryDecisionInput(BaseModel):
    notes: str = Field(default="", max_length=1000)


class RegistryRejectInput(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelRegistry:
    def __init__(
        self,
        governance: DatasetGovernanceStore,
        training_manager: ImageTrainingManager,
        evaluator: ModelEvaluator,
    ):
        self.governance = governance
        self.training_manager = training_manager
        self.evaluator = evaluator
        self.db_path = governance.db_path
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_registry_versions (
                    id TEXT PRIMARY KEY,
                    model_id TEXT UNIQUE NOT NULL,
                    version TEXT NOT NULL,
                    disease TEXT NOT NULL,
                    job_id TEXT UNIQUE,
                    parent_model_id TEXT,
                    snapshot_id TEXT,
                    artifact_dir TEXT NOT NULL,
                    weights_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    evaluation_id TEXT,
                    evaluation_decision TEXT,
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    training_initiator TEXT,
                    submitted_by TEXT,
                    registration_source TEXT,
                    approved_by TEXT,
                    approved_at TEXT,
                    approval_notes TEXT,
                    rejected_by TEXT,
                    rejected_at TEXT,
                    rejection_reason TEXT
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(model_registry_versions)").fetchall()
            }
            for col in ("training_initiator", "submitted_by", "registration_source"):
                if col not in existing_cols:
                    conn.execute(f"ALTER TABLE model_registry_versions ADD COLUMN {col} TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_registry_events (
                    id TEXT PRIMARY KEY,
                    model_version_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor_username TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    notes TEXT,
                    details_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )

    def _log_event(
        self,
        conn: sqlite3.Connection,
        model_version_id: str,
        event_type: str,
        actor: dict[str, Any],
        notes: str = "",
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO model_registry_events (
                id, model_version_id, event_type, actor_username, actor_role, notes, details_json, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                model_version_id,
                event_type,
                actor.get("username", "system"),
                actor.get("role", "system"),
                notes,
                json.dumps(details or {}),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    def _row_to_dict(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "model_id": r["model_id"],
            "version": r["version"],
            "disease": r["disease"],
            "job_id": r["job_id"],
            "parent_model_id": r["parent_model_id"],
            "snapshot_id": r["snapshot_id"],
            "artifact_dir": r["artifact_dir"],
            "weights_sha256": r["weights_sha256"],
            "status": r["status"],
            "evaluation_id": r["evaluation_id"],
            "evaluation_decision": r["evaluation_decision"],
            "created_by": r["created_by"],
            "created_at": r["created_at"],
            "training_initiator": r["training_initiator"] if "training_initiator" in r.keys() else None,
            "submitted_by": r["submitted_by"] if "submitted_by" in r.keys() else None,
            "registration_source": r["registration_source"] if "registration_source" in r.keys() else None,
            "approved_by": r["approved_by"],
            "approved_at": r["approved_at"],
            "approval_notes": r["approval_notes"],
            "rejected_by": r["rejected_by"],
            "rejected_at": r["rejected_at"],
            "rejection_reason": r["rejection_reason"],
        }

    def register_candidate(self, body: RegistryRegisterInput, *, actor: dict[str, Any]) -> dict[str, Any]:
        job = self.training_manager.get_job(body.job_id)
        if job["status"] != "completed":
            raise HTTPException(status_code=400, detail=f"Job {body.job_id} is {job['status']}, expected completed")

        artifacts = self.training_manager.get_artifacts(body.job_id)
        if not artifacts.get("integrity_verified"):
            raise HTTPException(status_code=400, detail="Candidate artifact integrity verification failed")

        artifact_dir = Path(job["artifact_dir"])
        weights_path = artifact_dir / "weights.pt"
        if not weights_path.exists():
            raise HTTPException(status_code=404, detail="Candidate weights.pt not found")
        weights_sha256 = _sha256_file(weights_path)
        manifest_path = artifact_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=400, detail="Candidate manifest.json is missing; refusing to invent model_id")
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid candidate manifest.json: {exc}") from exc
        canonical_model_id = manifest_data.get("model_id")
        if not isinstance(canonical_model_id, str) or not canonical_model_id.strip():
            raise HTTPException(status_code=400, detail="Candidate manifest.json is missing canonical model_id")
        from src.image_model import manifest_model_id
        if canonical_model_id != manifest_model_id(manifest_data):
            raise HTTPException(status_code=400, detail="Candidate manifest model_id does not match computed identity")
        canonical_model_id = canonical_model_id.strip()

        latest_eval = self.evaluator.latest_for_job(body.job_id)
        eval_id = latest_eval["id"] if latest_eval else None
        eval_decision = latest_eval["recommendation"] if latest_eval else None

        vid = str(uuid.uuid4())
        model_id = canonical_model_id
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            with self.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO model_registry_versions (
                        id, model_id, version, disease, job_id, parent_model_id, snapshot_id,
                        artifact_dir, weights_sha256, status, evaluation_id, evaluation_decision,
                        created_by, created_at, training_initiator, registration_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vid,
                        model_id,
                        body.version,
                        job["disease"],
                        body.job_id,
                        body.parent_model_id,
                        job.get("snapshot_id"),
                        str(artifact_dir),
                        weights_sha256,
                        "candidate",
                        eval_id,
                        eval_decision,
                        actor["username"],
                        now_iso,
                        (job.get("created_by").get("username") if isinstance(job.get("created_by"), dict) else job.get("created_by")) or actor["username"],
                        "automatic" if actor.get("role") == "system" else "manual",
                    ),
                )
                self._log_event(
                    conn,
                    vid,
                    "registered",
                    actor,
                    notes=body.notes or "",
                    details={"job_id": body.job_id, "weights_sha256": weights_sha256, "evaluation_id": eval_id},
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"Job or model version already registered: {exc}") from exc

        return self.get_version(vid)

    def get_by_model_id(self, model_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM model_registry_versions WHERE model_id = ?", (model_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def import_baseline(
        self,
        bundle_dir: Path,
        *,
        version: str = "baseline-imported",
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Idempotently register a verified configured baseline bundle without altering existing status."""
        sys_actor = actor or {"username": "system-startup", "role": "system"}
        bundle_dir = Path(bundle_dir).resolve()
        manifest_path = bundle_dir / "manifest.json"
        weights_path = bundle_dir / "weights.pt"
        if not manifest_path.exists() or not weights_path.exists():
            raise ValueError(f"Incomplete baseline bundle at {bundle_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        from src.image_model import manifest_model_id
        model_id = manifest.get("model_id")
        if not isinstance(model_id, str) or model_id != manifest_model_id(manifest):
            raise ValueError("Baseline manifest identity mismatch")
        actual_sha = _sha256_file(weights_path)
        if actual_sha != manifest.get("weights_sha256"):
            raise ValueError("Baseline weights SHA-256 mismatch")

        existing = self.get_by_model_id(model_id)
        if existing is not None:
            return existing

        vid = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO model_registry_versions (
                    id, model_id, version, disease, job_id, parent_model_id, snapshot_id,
                    artifact_dir, weights_sha256, status, evaluation_id, evaluation_decision,
                    created_by, created_at, training_initiator, registration_source,
                    approved_by, approved_at, approval_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid,
                    model_id,
                    version,
                    manifest["disease"],
                    None,
                    None,
                    None,
                    str(bundle_dir),
                    actual_sha,
                    "approved",
                    None,
                    "BASELINE_IMPORTED",
                    sys_actor["username"],
                    now_iso,
                    sys_actor["username"],
                    "baseline_import",
                    "system-baseline-import",
                    now_iso,
                    "Automatically imported configured research baseline at startup",
                ),
            )
            self._log_event(
                conn,
                vid,
                "baseline_imported",
                sys_actor,
                notes="Configured research baseline imported into registry",
                details={"bundle_dir": str(bundle_dir), "weights_sha256": actual_sha},
            )
        return self.get_version(vid)

    def get_version(self, version_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM model_registry_versions WHERE id = ?", (version_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Registered model version not found")
        return self._row_to_dict(row)

    def list_versions(self, limit: int = 50, status: Optional[str] = None) -> dict[str, Any]:
        with self.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM model_registry_versions WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM model_registry_versions ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
        items = [self._row_to_dict(r) for r in rows]
        return {"items": items, "total": len(items)}

    def verify_integrity(self, version_id: str, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        weights_path = Path(rec["artifact_dir"]) / "weights.pt"
        if not weights_path.exists():
            valid = False
            actual_sha = None
            reason = "weights.pt missing"
        else:
            actual_sha = _sha256_file(weights_path)
            valid = actual_sha == rec["weights_sha256"]
            reason = "ok" if valid else "weights_sha256 mismatch"

        with self.connect() as conn:
            if not valid:
                conn.execute(
                    "UPDATE model_registry_versions SET status = ? WHERE id = ?",
                    ("integrity_failed", version_id),
                )
            self._log_event(
                conn,
                version_id,
                "integrity_verified" if valid else "integrity_failed",
                actor,
                notes=reason,
                details={"expected_sha256": rec["weights_sha256"], "actual_sha256": actual_sha},
            )
        return {"valid": valid, "reason": reason, "actual_sha256": actual_sha, "version": self.get_version(version_id)}

    def submit_for_approval(self, version_id: str, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        if rec["status"] not in ("candidate", "rejected"):
            raise HTTPException(status_code=400, detail=f"Cannot submit model in status {rec['status']}")
        ver = self.verify_integrity(version_id, actor=actor)
        if not ver["valid"]:
            raise HTTPException(status_code=400, detail=f"Integrity check failed: {ver['reason']}")
        latest_eval = self.evaluator.latest_for_job(rec["job_id"]) if rec["job_id"] else None
        if not latest_eval:
            raise HTTPException(status_code=400, detail="An evaluation report is required before submitting for approval")

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE model_registry_versions
                SET status = ?, evaluation_id = ?, evaluation_decision = ?, submitted_by = ?
                WHERE id = ?
                """,
                ("pending_approval", latest_eval["id"], latest_eval["recommendation"], actor["username"], version_id),
            )
            self._log_event(
                conn,
                version_id,
                "submitted_for_approval",
                actor,
                details={"evaluation_id": latest_eval["id"], "evaluation_decision": latest_eval["recommendation"]},
            )
        return self.get_version(version_id)

    def check_eligibility(self, version_id: str, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        reasons: list[str] = []
        if rec["status"] != "pending_approval":
            reasons.append(f"Status is {rec['status']} (must be pending_approval)")
        blocked_actors = {
            a for a in (rec.get("created_by"), rec.get("training_initiator"), rec.get("submitted_by"))
            if a and a != "auto-scheduler"
        }
        if actor["username"] in blocked_actors:
            reasons.append("Reviewer cannot approve a model they initiated, registered, or submitted")

        latest_eval = self.evaluator.latest_for_job(rec["job_id"]) if rec.get("job_id") else None
        if not latest_eval:
            reasons.append("No evaluation report found for this candidate")
        elif latest_eval["recommendation"] not in ELIGIBLE_DECISIONS:
            reasons.append(
                f"Latest evaluation decision is {latest_eval['recommendation']} (requires IMPROVED or COMPARABLE)"
            )

        snapshot_valid = True
        if rec.get("snapshot_id"):
            try:
                ver_snap = self.governance.verify_snapshot(rec["snapshot_id"])
                snapshot_valid = bool(ver_snap.get("valid"))
                if not snapshot_valid:
                    reasons.append(f"Dataset snapshot {rec['snapshot_id']} failed integrity/validity verification")
            except Exception as exc:
                snapshot_valid = False
                reasons.append(f"Dataset snapshot verification error: {exc}")

        ver = self.verify_integrity(version_id, actor=actor)
        integrity_valid = bool(ver.get("valid"))
        if not integrity_valid:
            reasons.append(f"Artifact integrity check failed: {ver.get('reason')}")

        return {
            "eligible": len(reasons) == 0,
            "blocking_reasons": reasons,
            "latest_evaluation_id": latest_eval["id"] if latest_eval else None,
            "latest_evaluation_decision": latest_eval["recommendation"] if latest_eval else None,
            "snapshot_valid": snapshot_valid,
            "integrity_valid": integrity_valid,
        }

    def approve(self, version_id: str, body: RegistryDecisionInput, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        if rec["status"] != "pending_approval":
            raise HTTPException(status_code=400, detail=f"Model must be pending_approval to approve (got {rec['status']})")
        elig = self.check_eligibility(version_id, actor=actor)
        if not elig["eligible"]:
            # Sync stale evaluation reference if it changed
            if elig["latest_evaluation_id"] and elig["latest_evaluation_id"] != rec.get("evaluation_id"):
                with self.connect() as conn:
                    conn.execute(
                        "UPDATE model_registry_versions SET evaluation_id = ?, evaluation_decision = ? WHERE id = ?",
                        (elig["latest_evaluation_id"], elig["latest_evaluation_decision"], version_id),
                    )
            detail = "; ".join(elig["blocking_reasons"])
            status_code = 403 if "cannot approve a model they initiated" in detail else 400
            raise HTTPException(status_code=status_code, detail=detail)

        now_iso = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE model_registry_versions
                SET status = ?, evaluation_id = ?, evaluation_decision = ?,
                    approved_by = ?, approved_at = ?, approval_notes = ?
                WHERE id = ?
                """,
                (
                    "approved",
                    elig["latest_evaluation_id"],
                    elig["latest_evaluation_decision"],
                    actor["username"],
                    now_iso,
                    body.notes,
                    version_id,
                ),
            )
            self._log_event(
                conn,
                version_id,
                "approved",
                actor,
                notes=body.notes,
                details={"note": "Approval does not activate the model (Phase 7.5)"},
            )
        return self.get_version(version_id)

    def reject(self, version_id: str, body: RegistryRejectInput, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        if rec["status"] not in ("candidate", "pending_approval"):
            raise HTTPException(status_code=400, detail=f"Cannot reject model in status {rec['status']}")
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE model_registry_versions
                SET status = ?, rejected_by = ?, rejected_at = ?, rejection_reason = ?
                WHERE id = ?
                """,
                ("rejected", actor["username"], now_iso, body.reason, version_id),
            )
            self._log_event(conn, version_id, "rejected", actor, notes=body.reason)
        return self.get_version(version_id)

    def archive(self, version_id: str, *, actor: dict[str, Any]) -> dict[str, Any]:
        rec = self.get_version(version_id)
        if rec["status"] == "archived":
            return rec
        with self.connect() as conn:
            conn.execute("UPDATE model_registry_versions SET status = ? WHERE id = ?", ("archived", version_id))
            self._log_event(conn, version_id, "archived", actor)
        return self.get_version(version_id)

    def get_lineage(self, version_id: str) -> dict[str, Any]:
        chain: list[dict[str, Any]] = []
        seen: set[str] = set()
        current = self.get_version(version_id)
        chain.append(current)
        seen.add(current["model_id"])
        parent_id = current.get("parent_model_id")
        with self.connect() as conn:
            while parent_id and parent_id not in seen:
                row = conn.execute(
                    "SELECT * FROM model_registry_versions WHERE model_id = ? OR id = ?", (parent_id, parent_id)
                ).fetchone()
                if not row:
                    chain.append({"model_id": parent_id, "external_parent": True})
                    break
                p = self._row_to_dict(row)
                chain.append(p)
                seen.add(p["model_id"])
                parent_id = p.get("parent_model_id")
        return {"lineage": chain}

    def list_events(self, limit: int = 100) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM model_registry_events ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "model_version_id": r["model_version_id"],
                "event_type": r["event_type"],
                "actor_username": r["actor_username"],
                "actor_role": r["actor_role"],
                "notes": r["notes"],
                "details": json.loads(r["details_json"]),
                "timestamp": r["timestamp"],
            }
            for r in rows
        ]
        return {"items": items, "total": len(items)}


@lru_cache(maxsize=4)
def _cached_registry(db_path: str) -> ModelRegistry:
    return ModelRegistry(get_governance_store(), get_training_manager(), get_model_evaluator())


def get_model_registry() -> ModelRegistry:
    return _cached_registry(str(get_governance_store().db_path))


def create_registry_router(registry: Optional[ModelRegistry] = None) -> APIRouter:
    api = APIRouter(prefix="/api/registry", tags=["Model registry and approval governance"])

    def reg() -> ModelRegistry:
        return registry if registry is not None else get_model_registry()

    def _actor(request: Request, *roles: str) -> dict[str, Any]:
        principal = require_roles(request, *roles)
        return {key: principal[key] for key in ("id", "username", "role", "authenticated")}

    @api.get("/versions")
    def list_versions(request: Request, limit: int = Query(50, ge=1, le=200), status: Optional[str] = None):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return reg().list_versions(limit=limit, status=status)

    @api.post("/versions", status_code=201)
    def register_version(body: RegistryRegisterInput, request: Request):
        actor = _actor(request, "admin", "researcher", "reviewer")
        return reg().register_candidate(body, actor=actor)

    @api.get("/versions/{version_id}")
    def get_version(version_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return reg().get_version(version_id)

    @api.post("/versions/{version_id}/verify")
    def verify_version(version_id: str, request: Request):
        actor = _actor(request, "admin", "reviewer", "researcher")
        return reg().verify_integrity(version_id, actor=actor)

    @api.post("/versions/{version_id}/submit")
    def submit_version(version_id: str, request: Request):
        actor = _actor(request, "admin", "researcher", "reviewer")
        return reg().submit_for_approval(version_id, actor=actor)

    @api.post("/versions/{version_id}/approve")
    def approve_version(version_id: str, body: RegistryDecisionInput, request: Request):
        actor = _actor(request, "admin", "reviewer")
        return reg().approve(version_id, body, actor=actor)

    @api.post("/versions/{version_id}/reject")
    def reject_version(version_id: str, body: RegistryRejectInput, request: Request):
        actor = _actor(request, "admin", "reviewer")
        return reg().reject(version_id, body, actor=actor)

    @api.post("/versions/{version_id}/archive")
    def archive_version(version_id: str, request: Request):
        actor = _actor(request, "admin")
        return reg().archive(version_id, actor=actor)

    @api.get("/versions/{version_id}/eligibility")
    def version_eligibility(version_id: str, request: Request):
        actor = _actor(request, "admin", "reviewer", "researcher", "viewer")
        return reg().check_eligibility(version_id, actor=actor)

    @api.get("/versions/{version_id}/lineage")
    def version_lineage(version_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return reg().get_lineage(version_id)

    @api.get("/events")
    def list_events(request: Request, limit: int = Query(100, ge=1, le=500)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return reg().list_events(limit=limit)

    return api


router = create_registry_router()
