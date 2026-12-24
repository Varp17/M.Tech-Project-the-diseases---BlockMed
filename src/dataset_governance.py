"""Dataset governance: image review workflow, training eligibility, leakage guards,
withdrawal, and immutable versioned dataset snapshots.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from src.auth import require_roles
from src.image_intake import INTAKE_ID_RE, ImageIntakeStore, get_image_intake_store


DISEASE_LABEL_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "breast_cancer": {
        "disease": "breast_cancer",
        "modality": "oncology",
        "title": "Invasive Breast Carcinoma (H&E Histopathology)",
        "labels": {
            "0": "Benign Fibroadenoma / Non-invasive",
            "1": "Invasive Breast Carcinoma (IDC/ILC)",
        },
    },
    "tuberculosis": {
        "disease": "tuberculosis",
        "modality": "pulmonary",
        "title": "Pulmonary Tuberculosis (Chest Radiograph)",
        "labels": {
            "0": "Clear Apical Lung Fields",
            "1": "Active Pulmonary Tuberculosis",
        },
    },
    "pneumonia": {
        "disease": "pneumonia",
        "modality": "pulmonary",
        "title": "Bacterial / Viral Lobar Pneumonia (Chest Radiograph)",
        "labels": {
            "0": "Normal Clear Lung Parenchyma",
            "1": "Pneumonia / Alveolar Consolidation",
        },
    },
    "melanoma": {
        "disease": "melanoma",
        "modality": "dermatology",
        "title": "Cutaneous Malignant Melanoma (Dermoscopy)",
        "labels": {
            "0": "Benign Dysplastic Nevus",
            "1": "Cutaneous Malignant Melanoma",
        },
    },
}

VALID_REFERENCE_STANDARDS = {"unverified", "dataset_label", "pathology", "radiologist_consensus"}
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ReviewDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: int = Field(ge=1)
    review_status: Literal["under_review", "approved", "rejected", "revision_required"]
    reference_label: StrictInt | None = Field(default=None, ge=0, le=1)
    reference_standard: Literal["unverified", "dataset_label", "pathology", "radiologist_consensus"] = "unverified"
    comment: str = Field(default="", max_length=2000)
    rejection_reason: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_decision(self):
        if self.review_status == "approved":
            if self.reference_label is None or self.reference_standard == "unverified":
                raise ValueError("Approved images require a reference label (0 or 1) and a verified reference standard")
        if self.review_status in ("rejected", "revision_required"):
            reason = self.rejection_reason or self.comment
            if len(reason) < 3:
                raise ValueError(f"A reason or comment (at least 3 characters) is required for '{self.review_status}'")
        return self


class WithdrawInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: int = Field(ge=1)
    withdrawal_reason: str = Field(min_length=3, max_length=1000)


class AuthorizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: int = Field(ge=1)
    source: str = Field(min_length=3, max_length=128)
    evidence: str = Field(min_length=3, max_length=1000)


class SnapshotCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version: str = Field(min_length=1, max_length=64)
    disease: Literal["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]
    modality: Literal["oncology", "pulmonary", "dermatology"]
    description: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_version_and_context(self):
        if not VERSION_RE.fullmatch(self.version):
            raise ValueError("Version must use letters, digits, dots, underscores, or hyphens")
        expected_mod = DISEASE_LABEL_DEFINITIONS[self.disease]["modality"]
        if self.modality != expected_mod:
            raise ValueError(f"Disease '{self.disease}' requires modality '{expected_mod}'")
        return self


@lru_cache(maxsize=4)
def _load_public_benchmark_hashes(npz_path_str: str) -> Dict[str, Any]:
    """Load canonical RGB pixel_sha256 hashes from the local PneumoniaMNIST benchmark."""
    npz_path = Path(npz_path_str)
    result: Dict[str, Any] = {"available": False, "error": None, "train": set(), "val": set(), "test": set()}
    if not npz_path.is_file():
        result["error"] = f"Public benchmark file missing: {npz_path.name}"
        return result
    try:
        with np.load(npz_path) as data:
            for split_key, npz_key in (("train", "train_images"), ("val", "val_images"), ("test", "test_images")):
                if npz_key not in data.files or len(data[npz_key]) == 0:
                    result["error"] = f"Public benchmark incomplete: missing or empty '{npz_key}'"
                    return result
                for arr in data[npz_key]:
                    rgb_bytes = Image.fromarray(arr).convert("RGB").tobytes()
                    result[split_key].add(hashlib.sha256(rgb_bytes).hexdigest())
        result["available"] = True
        return result
    except Exception as exc:
        result["error"] = f"Public benchmark corrupted or unreadable: {exc}"
        return result


def get_public_pneumoniamnist_hashes() -> Dict[str, Any]:
    default_npz = Path(__file__).resolve().parents[1] / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"
    npz_path = Path(os.environ.get("BLOCKMED_PUBLIC_BENCHMARK_NPZ", default_npz)).resolve()
    return _load_public_benchmark_hashes(str(npz_path))


def is_public_holdout_image(pixel_sha256: str) -> Optional[str]:
    """Return 'validation' or 'test' if pixel_sha256 matches a public benchmark holdout image."""
    hashes = get_public_pneumoniamnist_hashes()
    if not hashes["available"]:
        return None
    if pixel_sha256 in hashes["test"]:
        return "test"
    if pixel_sha256 in hashes["val"]:
        return "validation"
    return None


def check_public_holdout_for_intake(pixel_sha256: str, source: str) -> Optional[str]:
    """Return an error detail string if intake into 'train' must be blocked."""
    hashes = get_public_pneumoniamnist_hashes()
    if not hashes["available"]:
        if source == "dataset_image":
            return f"Public benchmark manifest unavailable ({hashes['error']}); cannot verify dataset_image holdout status"
        return None
    if pixel_sha256 in hashes["test"]:
        return "Public benchmark test image cannot be submitted into the training split"
    if pixel_sha256 in hashes["val"]:
        return "Public benchmark validation image cannot be submitted into the training split"
    return None


class DatasetGovernanceStore:
    """Transactional governance layer extending ImageIntakeStore."""

    def __init__(self, intake_store: ImageIntakeStore):
        self.intake = intake_store
        self.db_path = intake_store.db_path
        self.storage_dir = intake_store.storage_dir
        self._migrate()

    @contextmanager
    def connect(self):
        with self.intake.connect() as conn:
            yield conn

    def _migrate(self) -> None:
        with self.connect() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(image_intake)").fetchall()}
            alter_stmts = [
                ("revision", "ALTER TABLE image_intake ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"),
                ("reference_label", "ALTER TABLE image_intake ADD COLUMN reference_label INTEGER"),
                ("reference_standard", "ALTER TABLE image_intake ADD COLUMN reference_standard TEXT NOT NULL DEFAULT 'unverified'"),
                ("reviewed_by_username", "ALTER TABLE image_intake ADD COLUMN reviewed_by_username TEXT"),
                ("reviewed_at", "ALTER TABLE image_intake ADD COLUMN reviewed_at TEXT"),
                ("withdrawn_at", "ALTER TABLE image_intake ADD COLUMN withdrawn_at TEXT"),
                ("research_auth_status", "ALTER TABLE image_intake ADD COLUMN research_auth_status TEXT NOT NULL DEFAULT 'missing'"),
                ("research_auth_json", "ALTER TABLE image_intake ADD COLUMN research_auth_json TEXT"),
            ]
            for col_name, stmt in alter_stmts:
                if col_name not in cols:
                    conn.execute(stmt)

            conn.executescript("""
                CREATE TABLE IF NOT EXISTS image_review_history (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    intake_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    operation TEXT NOT NULL,
                    from_status TEXT,
                    to_status TEXT NOT NULL,
                    reference_label INTEGER,
                    reference_standard TEXT,
                    comment TEXT NOT NULL DEFAULT '',
                    rejection_reason TEXT NOT NULL DEFAULT '',
                    withdrawal_reason TEXT NOT NULL DEFAULT '',
                    actor_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    document TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS review_history_intake ON image_review_history(intake_id);

                CREATE TABLE IF NOT EXISTS dataset_snapshots (
                    id TEXT PRIMARY KEY,
                    version TEXT NOT NULL UNIQUE,
                    disease TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    manifest_sha256 TEXT NOT NULL,
                    invalidated INTEGER NOT NULL DEFAULT 0,
                    invalidation_reason TEXT NOT NULL DEFAULT '',
                    invalidated_at TEXT,
                    created_by_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    document TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS dataset_snapshot_items (
                    snapshot_id TEXT NOT NULL,
                    intake_id TEXT NOT NULL,
                    PRIMARY KEY(snapshot_id, intake_id)
                );
                CREATE INDEX IF NOT EXISTS snapshot_items_intake ON dataset_snapshot_items(intake_id);

                CREATE TABLE IF NOT EXISTS model_lineage_flags (
                    id TEXT PRIMARY KEY,
                    snapshot_id TEXT NOT NULL,
                    intake_id TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    flagged_at TEXT NOT NULL,
                    resolved INTEGER NOT NULL DEFAULT 0,
                    note TEXT NOT NULL
                );
            """)

    def evaluate_training_eligibility(self, record: dict, *, conn: Optional[sqlite3.Connection] = None) -> dict:
        """Centralized eligibility engine. Never trusts client-supplied eligibility flags."""
        reasons: List[str] = []
        checks: Dict[str, bool] = {}

        # 1. Image validation passed
        valid_fmt = record.get("detected_format") in {"JPEG", "PNG", "WEBP"}
        valid_dims = (record.get("width", 0) >= 16) and (record.get("height", 0) >= 16)
        valid_size = 0 < record.get("byte_size", 0) <= 10 * 1024 * 1024
        checks["validation_passed"] = bool(valid_fmt and valid_dims and valid_size)
        if not checks["validation_passed"]:
            reasons.append("Image format, dimensions, or size validation failed")

        # 2. Authorized independent reviewer approved
        review_status = record.get("review_status")
        submitted_by = record.get("submitted_by") or {}
        reviewed_by = record.get("reviewed_by") or {}
        independent = bool(
            reviewed_by.get("username")
            and reviewed_by.get("username") != submitted_by.get("username")
        )
        checks["independent_reviewer_approved"] = (review_status == "approved") and independent
        if review_status != "approved":
            reasons.append(f"Review status is '{review_status}', not 'approved'")
        elif not independent:
            reasons.append("Independent reviewer approval is missing")

        # 3. Valid supported reference label
        ref_label = record.get("reference_label")
        ref_std = record.get("reference_standard", "unverified")
        checks["valid_reference_label"] = (ref_label in (0, 1)) and (ref_std in {"dataset_label", "pathology", "radiologist_consensus"})
        if not checks["valid_reference_label"]:
            reasons.append("Valid human reference label (0 or 1) and verified reference standard are required")

        # 4. Complete provenance
        prov_fields = ("image_sha256", "pixel_sha256", "stored_sha256", "source", "hospital_id", "patient_id")
        checks["provenance_complete"] = all(bool(record.get(f)) for f in prov_fields)
        if not checks["provenance_complete"]:
            reasons.append("Incomplete dataset provenance metadata")

        # 5. Belongs to training partition
        checks["training_partition"] = (record.get("split") == "train")
        if not checks["training_partition"]:
            reasons.append(f"Record belongs to '{record.get('split')}' partition, not 'train'")

        # 6. Not withdrawn or rejected
        checks["not_withdrawn_or_rejected"] = review_status not in ("withdrawn", "rejected")
        if not checks["not_withdrawn_or_rejected"]:
            reasons.append(f"Record is '{review_status}' and permanently excluded from training")

        # 7. Duplicate & leakage checks
        no_leakage = True
        hashes = get_public_pneumoniamnist_hashes()
        if not hashes["available"]:
            no_leakage = False
            reasons.append(f"Public benchmark manifest unavailable or corrupted ({hashes['error']}); cannot verify holdout leakage")
        else:
            holdout_match = is_public_holdout_image(record.get("pixel_sha256", ""))
            if holdout_match and record.get("split") == "train":
                no_leakage = False
                reasons.append(f"Public benchmark {holdout_match} image cannot be used in training split")

        if conn is not None:
            split_conflict = conn.execute(
                "SELECT id FROM image_intake WHERE id != ? AND patient_id = ? AND split != ? LIMIT 1",
                (record["id"], record.get("patient_id", ""), record.get("split", "")),
            ).fetchone()
            if split_conflict:
                no_leakage = False
                reasons.append("Cross-partition patient split conflict detected")
        checks["no_duplicate_or_leakage"] = no_leakage

        # 8. Stored image integrity verified
        stored_ok = False
        stored_filename = record.get("stored_filename", "")
        if stored_filename:
            target = (self.storage_dir / stored_filename).resolve()
            if target.parent == self.storage_dir and target.is_file():
                actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
                stored_ok = (actual_sha == record.get("stored_sha256"))
        checks["stored_integrity_verified"] = stored_ok
        if not stored_ok:
            reasons.append("Stored image file is missing or failed SHA-256 integrity check")

        # 9. Explicit research-use authorization recorded and not revoked
        prov = record.get("provenance") or {}
        auth = record.get("research_authorization") or {}
        auth_ok = (
            auth.get("status") == "authorized"
            and bool(auth.get("authorized_by"))
            and bool(auth.get("authorized_at"))
            and bool(auth.get("evidence"))
            and auth.get("source") not in ("local_research_intake_portal", "pending_explicit_authorization", "", None)
            and record.get("intake_scope") == "research_dataset_intake"
            and prov.get("clinical_use") is False
        )
        checks["research_authorization_recorded"] = auth_ok
        if not auth_ok:
            status = auth.get("status") or "missing"
            reasons.append(f"Explicit research-use authorization is '{status}' (requires explicit authorization with evidence, source, actor, and timestamp)")

        eligible = all(checks.values())
        return {"eligible": eligible, "reasons": reasons, "checks": checks}

    def review_image(self, intake_id: str, body: ReviewDecisionInput, *, actor: dict) -> dict:
        if not INTAKE_ID_RE.fullmatch(intake_id):
            raise HTTPException(status_code=404, detail="Intake record not found")
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT document, revision FROM image_intake WHERE id = ?", (intake_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Intake record not found")
            record = json.loads(row["document"])
            current_rev = int(record.get("revision", row["revision"] or 1))
            if current_rev != body.revision:
                raise HTTPException(status_code=409, detail="Record changed concurrently; reload before submitting review")
            if record.get("review_status") == "withdrawn":
                raise HTTPException(status_code=409, detail="Withdrawn records cannot be reviewed or modified")

            submitted_by = record.get("submitted_by") or {}
            if body.review_status == "approved":
                if submitted_by.get("username") and submitted_by.get("username") == actor.get("username"):
                    raise HTTPException(
                        status_code=403,
                        detail="Submitters cannot approve their own contributions; independent review is required",
                    )

            prev_status = record.get("review_status", "pending_review")
            new_rev = current_rev + 1
            record["revision"] = new_rev
            record["review_status"] = body.review_status
            if body.reference_label is not None:
                record["reference_label"] = int(body.reference_label)
                record["reference_standard"] = body.reference_standard
            elif body.review_status in ("rejected", "revision_required"):
                record["reference_standard"] = body.reference_standard
            record["review_comment"] = body.comment
            record["rejection_reason"] = body.rejection_reason if body.review_status in ("rejected", "revision_required") else ""
            record["reviewed_by"] = actor
            record["reviewed_at"] = now

            elig = self.evaluate_training_eligibility(record, conn=conn)
            record["training_eligible"] = elig["eligible"]
            record["eligibility_reasons"] = elig["reasons"]
            record["eligibility_checks"] = elig["checks"]
            record.setdefault("provenance", {})["training_eligible"] = elig["eligible"]

            conn.execute(
                """UPDATE image_intake SET
                    review_status = ?, training_eligible = ?, revision = ?,
                    reference_label = ?, reference_standard = ?,
                    reviewed_by_username = ?, reviewed_at = ?, document = ?
                   WHERE id = ?""",
                (
                    record["review_status"],
                    int(elig["eligible"]),
                    new_rev,
                    record.get("reference_label"),
                    record.get("reference_standard", "unverified"),
                    actor.get("username"),
                    now,
                    json.dumps(record),
                    intake_id,
                ),
            )
            conn.execute(
                """INSERT INTO image_review_history (
                    intake_id, revision, operation, from_status, to_status,
                    reference_label, reference_standard, comment, rejection_reason,
                    withdrawal_reason, actor_json, timestamp, document
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    intake_id,
                    new_rev,
                    "review_decision",
                    prev_status,
                    body.review_status,
                    record.get("reference_label"),
                    record.get("reference_standard", "unverified"),
                    body.comment,
                    record.get("rejection_reason", ""),
                    "",
                    json.dumps(actor),
                    now,
                    json.dumps(record),
                ),
            )
        return record

    def withdraw_image(self, intake_id: str, body: WithdrawInput, *, actor: dict) -> dict:
        if not INTAKE_ID_RE.fullmatch(intake_id):
            raise HTTPException(status_code=404, detail="Intake record not found")
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT document, revision FROM image_intake WHERE id = ?", (intake_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Intake record not found")
            record = json.loads(row["document"])
            current_rev = int(record.get("revision", row["revision"] or 1))
            if current_rev != body.revision:
                raise HTTPException(status_code=409, detail="Record changed concurrently; reload before withdrawing")
            if record.get("review_status") == "withdrawn":
                raise HTTPException(status_code=409, detail="Record is already withdrawn")

            submitted_by = record.get("submitted_by") or {}
            if actor.get("role") == "researcher" and submitted_by.get("username") != actor.get("username"):
                raise HTTPException(status_code=403, detail="Researchers can only withdraw their own contributions")

            prev_status = record.get("review_status", "pending_review")
            new_rev = current_rev + 1
            record["revision"] = new_rev
            record["review_status"] = "withdrawn"
            record["training_eligible"] = False
            record["withdrawn_at"] = now
            record["withdrawal_reason"] = body.withdrawal_reason
            record["withdrawn_by"] = actor
            record["eligibility_reasons"] = ["Record is 'withdrawn' and permanently excluded from training"]
            record.setdefault("provenance", {})["training_eligible"] = False

            conn.execute(
                """UPDATE image_intake SET
                    review_status = 'withdrawn', training_eligible = 0, revision = ?,
                    withdrawn_at = ?, document = ?
                   WHERE id = ?""",
                (new_rev, now, json.dumps(record), intake_id),
            )
            conn.execute(
                """INSERT INTO image_review_history (
                    intake_id, revision, operation, from_status, to_status,
                    reference_label, reference_standard, comment, rejection_reason,
                    withdrawal_reason, actor_json, timestamp, document
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    intake_id,
                    new_rev,
                    "withdraw",
                    prev_status,
                    "withdrawn",
                    record.get("reference_label"),
                    record.get("reference_standard", "unverified"),
                    "",
                    "",
                    body.withdrawal_reason,
                    json.dumps(actor),
                    now,
                    json.dumps(record),
                ),
            )

            # Invalidate affected dataset snapshots and flag model lineage
            affected_rows = conn.execute(
                "SELECT snapshot_id FROM dataset_snapshot_items WHERE intake_id = ?",
                (intake_id,),
            ).fetchall()
            affected_snapshots = [r["snapshot_id"] for r in affected_rows]
            for snap_id in affected_snapshots:
                conn.execute(
                    """UPDATE dataset_snapshots SET
                        invalidated = 1,
                        invalidation_reason = ?,
                        invalidated_at = ?
                       WHERE id = ?""",
                    (f"Contribution {intake_id} withdrawn: {body.withdrawal_reason}", now, snap_id),
                )
                conn.execute(
                    """INSERT INTO model_lineage_flags (id, snapshot_id, intake_id, reason, flagged_at, resolved, note)
                       VALUES (?, ?, ?, ?, ?, 0, ?)""",
                    (
                        str(uuid4()),
                        snap_id,
                        intake_id,
                        body.withdrawal_reason,
                        now,
                        "Withdrawn record excluded from future training and snapshot invalidated; "
                        "withdrawal does not automatically remove learned information from previously trained models.",
                    ),
                )

        return {
            "record": record,
            "affected_snapshot_ids": affected_snapshots,
            "lineage_flagged": len(affected_snapshots) > 0,
            "note": "Withdrawn record excluded from future training. Previously trained models are flagged for assessment.",
        }

    def authorize_research_use(self, intake_id: str, body: AuthorizationInput, *, actor: dict) -> dict:
        if not INTAKE_ID_RE.fullmatch(intake_id):
            raise HTTPException(status_code=404, detail="Intake record not found")
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT document, revision FROM image_intake WHERE id = ?", (intake_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Intake record not found")
            record = json.loads(row["document"])
            current_rev = int(record.get("revision", row["revision"] or 1))
            if current_rev != body.revision:
                raise HTTPException(status_code=409, detail="Record changed concurrently; reload before authorizing")
            if record.get("review_status") == "withdrawn":
                raise HTTPException(status_code=409, detail="Withdrawn records cannot be authorized")

            new_rev = current_rev + 1
            record["revision"] = new_rev
            auth = {
                "status": "authorized",
                "source": body.source,
                "evidence": body.evidence,
                "authorized_by": actor,
                "authorized_at": now,
                "revoked_at": None,
                "revocation_reason": "",
            }
            record["research_authorization"] = auth
            elig = self.evaluate_training_eligibility(record, conn=conn)
            record["training_eligible"] = elig["eligible"]
            record["eligibility_reasons"] = elig["reasons"]
            record["eligibility_checks"] = elig["checks"]
            record.setdefault("provenance", {})["training_eligible"] = elig["eligible"]

            conn.execute(
                """UPDATE image_intake SET
                    training_eligible = ?, revision = ?, research_auth_status = 'authorized',
                    research_auth_json = ?, document = ?
                   WHERE id = ?""",
                (int(elig["eligible"]), new_rev, json.dumps(auth), json.dumps(record), intake_id),
            )
            conn.execute(
                """INSERT INTO image_review_history (
                    intake_id, revision, operation, from_status, to_status,
                    reference_label, reference_standard, comment, rejection_reason,
                    withdrawal_reason, actor_json, timestamp, document
                ) VALUES (?, ?, 'authorization_granted', ?, ?, ?, ?, ?, '', '', ?, ?, ?)""",
                (
                    intake_id,
                    new_rev,
                    record.get("review_status"),
                    record.get("review_status"),
                    record.get("reference_label"),
                    record.get("reference_standard", "unverified"),
                    f"Authorized ({body.source}): {body.evidence}",
                    json.dumps(actor),
                    now,
                    json.dumps(record),
                ),
            )
        return record

    def revoke_authorization(self, intake_id: str, body: WithdrawInput, *, actor: dict) -> dict:
        if not INTAKE_ID_RE.fullmatch(intake_id):
            raise HTTPException(status_code=404, detail="Intake record not found")
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT document, revision FROM image_intake WHERE id = ?", (intake_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Intake record not found")
            record = json.loads(row["document"])
            current_rev = int(record.get("revision", row["revision"] or 1))
            if current_rev != body.revision:
                raise HTTPException(status_code=409, detail="Record changed concurrently; reload before revoking authorization")
            submitted_by = record.get("submitted_by") or {}
            if actor.get("role") == "researcher" and submitted_by.get("username") != actor.get("username"):
                raise HTTPException(status_code=403, detail="Researchers can only revoke authorization on their own contributions")

            new_rev = current_rev + 1
            record["revision"] = new_rev
            record["training_eligible"] = False
            auth = record.setdefault("research_authorization", {})
            auth.update({
                "status": "revoked",
                "revoked_at": now,
                "revoked_by": actor,
                "revocation_reason": body.withdrawal_reason,
            })
            elig = self.evaluate_training_eligibility(record, conn=conn)
            record["eligibility_reasons"] = elig["reasons"]
            record["eligibility_checks"] = elig["checks"]
            record.setdefault("provenance", {})["training_eligible"] = False

            conn.execute(
                """UPDATE image_intake SET
                    training_eligible = 0, revision = ?, research_auth_status = 'revoked',
                    research_auth_json = ?, document = ?
                   WHERE id = ?""",
                (new_rev, json.dumps(auth), json.dumps(record), intake_id),
            )
            conn.execute(
                """INSERT INTO image_review_history (
                    intake_id, revision, operation, from_status, to_status,
                    reference_label, reference_standard, comment, rejection_reason,
                    withdrawal_reason, actor_json, timestamp, document
                ) VALUES (?, ?, 'authorization_revoked', ?, ?, ?, ?, '', '', ?, ?, ?, ?)""",
                (
                    intake_id,
                    new_rev,
                    record.get("review_status"),
                    record.get("review_status"),
                    record.get("reference_label"),
                    record.get("reference_standard", "unverified"),
                    body.withdrawal_reason,
                    json.dumps(actor),
                    now,
                    json.dumps(record),
                ),
            )

            affected_rows = conn.execute(
                "SELECT snapshot_id FROM dataset_snapshot_items WHERE intake_id = ?",
                (intake_id,),
            ).fetchall()
            affected_snapshots = [r["snapshot_id"] for r in affected_rows]
            for snap_id in affected_snapshots:
                conn.execute(
                    """UPDATE dataset_snapshots SET
                        invalidated = 1,
                        invalidation_reason = ?,
                        invalidated_at = ?
                       WHERE id = ?""",
                    (f"Authorization revoked for {intake_id}: {body.withdrawal_reason}", now, snap_id),
                )

        return {"record": record, "affected_snapshot_ids": affected_snapshots}

    def get_history(self, intake_id: Optional[str] = None, limit: int = 100) -> dict:
        with self.connect() as conn:
            if intake_id:
                rows = conn.execute(
                    "SELECT * FROM image_review_history WHERE intake_id = ? ORDER BY event_id DESC LIMIT ?",
                    (intake_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM image_review_history ORDER BY event_id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        items = []
        for r in rows:
            items.append({
                "event_id": r["event_id"],
                "intake_id": r["intake_id"],
                "revision": r["revision"],
                "operation": r["operation"],
                "from_status": r["from_status"],
                "to_status": r["to_status"],
                "reference_label": r["reference_label"],
                "reference_standard": r["reference_standard"],
                "comment": r["comment"],
                "rejection_reason": r["rejection_reason"],
                "withdrawal_reason": r["withdrawal_reason"],
                "actor": json.loads(r["actor_json"]),
                "timestamp": r["timestamp"],
            })
        return {"items": items, "total": len(items)}

    def data_quality_report(self) -> dict:
        with self.connect() as conn:
            rows = conn.execute("SELECT document FROM image_intake ORDER BY submitted_at DESC").fetchall()
            flags = conn.execute("SELECT * FROM model_lineage_flags ORDER BY flagged_at DESC").fetchall()

        records = [json.loads(r["document"]) for r in rows]
        integrity_failures = []
        leakage_warnings = []
        ineligible_approved = []

        for rec in records:
            target = (self.storage_dir / rec.get("stored_filename", "")).resolve()
            if target.parent != self.storage_dir or not target.is_file():
                integrity_failures.append({"intake_id": rec["id"], "issue": "Stored image file missing"})
            else:
                actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
                if actual_sha != rec.get("stored_sha256"):
                    integrity_failures.append({"intake_id": rec["id"], "issue": "Stored image SHA-256 mismatch"})

            holdout = is_public_holdout_image(rec.get("pixel_sha256", ""))
            if holdout and rec.get("split") == "train":
                leakage_warnings.append({
                    "intake_id": rec["id"],
                    "issue": f"Public benchmark {holdout} image in training split",
                })

            if rec.get("review_status") == "approved" and rec.get("split") == "train" and not rec.get("training_eligible"):
                ineligible_approved.append({
                    "intake_id": rec["id"],
                    "reasons": rec.get("eligibility_reasons", []),
                })

        return {
            "total_records": len(records),
            "integrity_failures": integrity_failures,
            "integrity_failure_count": len(integrity_failures),
            "leakage_warnings": leakage_warnings,
            "ineligible_approved": ineligible_approved,
            "model_lineage_flags": [dict(f) for f in flags],
        }

    def create_snapshot(self, body: SnapshotCreateInput, *, actor: dict) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        snap_id = str(uuid4())
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT id FROM dataset_snapshots WHERE version = ?", (body.version,)).fetchone()
            if exists:
                raise HTTPException(status_code=409, detail=f"Dataset snapshot version '{body.version}' already exists")

            rows = conn.execute(
                "SELECT document FROM image_intake WHERE disease = ? AND modality = ? AND review_status = 'approved'",
                (body.disease, body.modality),
            ).fetchall()

            included = []
            for r in rows:
                rec = json.loads(r["document"])
                elig = self.evaluate_training_eligibility(rec, conn=conn)
                if rec.get("split") == "train":
                    if not elig["eligible"]:
                        continue
                else:
                    # Validation/test records must pass all checks except training_partition
                    non_train_ok = all(v for k, v in elig["checks"].items() if k != "training_partition")
                    if not non_train_ok:
                        continue
                included.append(rec)

            if not included:
                raise HTTPException(
                    status_code=400,
                    detail=f"No approved, integrity-verified records available for {body.disease} ({body.modality})",
                )

            included.sort(key=lambda x: x["id"])
            manifest_entries = [
                {
                    "id": rec["id"],
                    "sample_id": rec["sample_id"],
                    "split": rec["split"],
                    "reference_label": rec["reference_label"],
                    "reference_standard": rec["reference_standard"],
                    "revision": rec["revision"],
                    "image_sha256": rec["image_sha256"],
                    "stored_sha256": rec["stored_sha256"],
                    "source": rec["source"],
                }
                for rec in included
            ]
            manifest_sha256 = hashlib.sha256(
                json.dumps(manifest_entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()

            split_counts = {"train": 0, "validation": 0, "test": 0}
            class_dist = {"0": 0, "1": 0}
            split_class_dist = {
                "train": {"0": 0, "1": 0},
                "validation": {"0": 0, "1": 0},
                "test": {"0": 0, "1": 0},
            }
            source_dist: Dict[str, int] = {}
            for rec in included:
                sp = rec["split"]
                split_counts[sp] = split_counts.get(sp, 0) + 1
                lbl_key = str(rec["reference_label"])
                class_dist[lbl_key] = class_dist.get(lbl_key, 0) + 1
                split_class_dist.setdefault(sp, {"0": 0, "1": 0})
                split_class_dist[sp][lbl_key] = split_class_dist[sp].get(lbl_key, 0) + 1
                src = rec["source"]
                source_dist[src] = source_dist.get(src, 0) + 1

            snapshot = {
                "id": snap_id,
                "version": body.version,
                "disease": body.disease,
                "modality": body.modality,
                "description": body.description,
                "created_at": now,
                "created_by": actor,
                "manifest_sha256": manifest_sha256,
                "total_records": len(included),
                "train_count": split_counts["train"],
                "validation_count": split_counts["validation"],
                "test_count": split_counts["test"],
                "class_distribution": class_dist,
                "split_class_distribution": split_class_dist,
                "source_distribution": source_dist,
                "record_ids": [rec["id"] for rec in included],
                "records": manifest_entries,
                "invalidated": False,
                "invalidation_reason": "",
                "invalidated_at": None,
            }

            conn.execute(
                """INSERT INTO dataset_snapshots (
                    id, version, disease, modality, manifest_sha256,
                    invalidated, invalidation_reason, invalidated_at,
                    created_by_json, created_at, document
                ) VALUES (?, ?, ?, ?, ?, 0, '', NULL, ?, ?, ?)""",
                (snap_id, body.version, body.disease, body.modality, manifest_sha256, json.dumps(actor), now, json.dumps(snapshot)),
            )
            for rec in included:
                conn.execute("INSERT INTO dataset_snapshot_items VALUES (?, ?)", (snap_id, rec["id"]))

        return snapshot

    def list_snapshots(self) -> dict:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT invalidated, invalidation_reason, invalidated_at, document FROM dataset_snapshots ORDER BY created_at DESC"
            ).fetchall()
        items = []
        for r in rows:
            doc = json.loads(r["document"])
            doc["invalidated"] = bool(r["invalidated"])
            doc["invalidation_reason"] = r["invalidation_reason"]
            doc["invalidated_at"] = r["invalidated_at"]
            items.append(doc)
        return {"items": items, "total": len(items)}

    def get_snapshot(self, snapshot_id: str) -> dict:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT invalidated, invalidation_reason, invalidated_at, document FROM dataset_snapshots WHERE id = ?",
                (snapshot_id,),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Dataset snapshot not found")
        doc = json.loads(row["document"])
        doc["invalidated"] = bool(row["invalidated"])
        doc["invalidation_reason"] = row["invalidation_reason"]
        doc["invalidated_at"] = row["invalidated_at"]
        return doc

    def verify_snapshot(self, snapshot_id: str) -> dict:
        snap = self.get_snapshot(snapshot_id)
        recomputed_sha = hashlib.sha256(
            json.dumps(snap["records"], sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        manifest_match = (recomputed_sha == snap["manifest_sha256"])

        missing_or_corrupt = []
        withdrawn_records = []
        outdated_records = []
        with self.connect() as conn:
            for entry in snap["records"]:
                row = conn.execute(
                    "SELECT review_status, stored_filename, stored_sha256, revision, reference_label, document FROM image_intake WHERE id = ?",
                    (entry["id"],),
                ).fetchone()
                if not row:
                    missing_or_corrupt.append({"id": entry["id"], "issue": "Record missing from database"})
                    continue
                if row["review_status"] == "withdrawn":
                    withdrawn_records.append(entry["id"])
                doc = json.loads(row["document"])
                current_rev = int(doc.get("revision", row["revision"] or 1))
                current_label = doc.get("reference_label")
                current_status = doc.get("review_status")
                auth_status = (doc.get("research_authorization") or {}).get("status", "missing")
                if (
                    current_rev != entry["revision"]
                    or current_label != entry["reference_label"]
                    or current_status != "approved"
                    or auth_status != "authorized"
                ):
                    outdated_records.append({
                        "id": entry["id"],
                        "expected_revision": entry["revision"],
                        "current_revision": current_rev,
                        "expected_label": entry["reference_label"],
                        "current_label": current_label,
                        "current_status": current_status,
                        "research_auth_status": auth_status,
                    })
                target = (self.storage_dir / row["stored_filename"]).resolve()
                if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != entry["stored_sha256"]:
                    missing_or_corrupt.append({"id": entry["id"], "issue": "Stored image missing or hash mismatch"})

        outdated = len(outdated_records) > 0
        valid = manifest_match and not snap["invalidated"] and not missing_or_corrupt and not withdrawn_records and not outdated
        return {
            "snapshot_id": snapshot_id,
            "version": snap["version"],
            "valid": valid,
            "manifest_hash_verified": manifest_match,
            "invalidated": snap["invalidated"],
            "invalidation_reason": snap["invalidation_reason"],
            "outdated": outdated,
            "outdated_records": outdated_records,
            "withdrawn_record_ids": withdrawn_records,
            "file_integrity_errors": missing_or_corrupt,
        }

    def compare_snapshots(self, base_id: str, target_id: str) -> dict:
        base = self.get_snapshot(base_id)
        target = self.get_snapshot(target_id)
        base_ids = set(base["record_ids"])
        target_ids = set(target["record_ids"])
        return {
            "base": {"id": base["id"], "version": base["version"], "total": base["total_records"]},
            "target": {"id": target["id"], "version": target["version"], "total": target["total_records"]},
            "added_record_ids": sorted(target_ids - base_ids),
            "removed_record_ids": sorted(base_ids - target_ids),
            "unchanged_count": len(base_ids & target_ids),
            "train_delta": target["train_count"] - base["train_count"],
            "validation_delta": target["validation_count"] - base["validation_count"],
            "test_delta": target["test_count"] - base["test_count"],
        }

    def health_summary(self) -> dict:
        with self.connect() as conn:
            counts = conn.execute(
                """SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN review_status = 'pending_review' THEN 1 ELSE 0 END) AS pending_review,
                    SUM(CASE WHEN review_status = 'under_review' THEN 1 ELSE 0 END) AS under_review,
                    SUM(CASE WHEN review_status = 'approved' THEN 1 ELSE 0 END) AS approved,
                    SUM(CASE WHEN review_status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
                    SUM(CASE WHEN review_status = 'withdrawn' THEN 1 ELSE 0 END) AS withdrawn,
                    SUM(CASE WHEN review_status = 'revision_required' THEN 1 ELSE 0 END) AS revision_required,
                    SUM(CASE WHEN training_eligible = 1 THEN 1 ELSE 0 END) AS training_eligible,
                    SUM(CASE WHEN split IN ('validation', 'test') AND review_status = 'approved' THEN 1 ELSE 0 END) AS val_test_approved
                   FROM image_intake"""
            ).fetchone()
            latest_snap = conn.execute(
                "SELECT id, version, invalidated, document FROM dataset_snapshots ORDER BY created_at DESC LIMIT 1"
            ).fetchone()

        quality = self.data_quality_report()
        eligible_count = int(counts["training_eligible"] or 0)
        integrity_failures = quality["integrity_failure_count"]
        benchmark_status = get_public_pneumoniamnist_hashes()
        blocking_reasons = []
        if not benchmark_status["available"]:
            blocking_reasons.append(f"Public benchmark manifest unavailable: {benchmark_status['error']}")
        if eligible_count == 0:
            blocking_reasons.append("No approved training-eligible images available")
        if integrity_failures > 0:
            blocking_reasons.append(f"{integrity_failures} dataset integrity failure(s) detected")

        if not latest_snap:
            blocking_reasons.append("No verified dataset snapshot exists")
        else:
            snap_doc = json.loads(latest_snap["document"])
            snap_verify = self.verify_snapshot(latest_snap["id"])
            if latest_snap["invalidated"] or not snap_verify["valid"]:
                blocking_reasons.append(f"Latest snapshot {latest_snap['version']} is invalidated or outdated")
            if snap_doc.get("train_count", 0) == 0:
                blocking_reasons.append(f"Latest snapshot {latest_snap['version']} contains 0 training records")
            train_dist = (snap_doc.get("split_class_distribution") or {}).get("train") or {}
            if train_dist.get("0", 0) == 0 or train_dist.get("1", 0) == 0:
                blocking_reasons.append(
                    f"Latest snapshot {latest_snap['version']} training partition requires both classes (0 and 1) represented"
                )

        readiness_by_disease = {}
        with self.connect() as conn:
            for d_key, d_info in DISEASE_LABEL_DEFINITIONS.items():
                d_snap = conn.execute(
                    "SELECT id, version, invalidated, document FROM dataset_snapshots WHERE disease = ? ORDER BY created_at DESC LIMIT 1",
                    (d_key,),
                ).fetchone()
                d_reasons = []
                if not benchmark_status["available"]:
                    d_reasons.append("Public benchmark manifest unavailable")
                if integrity_failures > 0:
                    d_reasons.append(f"{integrity_failures} dataset integrity failure(s)")
                if not d_snap:
                    d_reasons.append("No verified dataset snapshot exists")
                else:
                    d_doc = json.loads(d_snap["document"])
                    d_ver = self.verify_snapshot(d_snap["id"])
                    if d_snap["invalidated"] or not d_ver["valid"]:
                        d_reasons.append(f"Snapshot {d_snap['version']} is invalidated or outdated")
                    if d_doc.get("train_count", 0) == 0:
                        d_reasons.append(f"Snapshot {d_snap['version']} has 0 training records")
                    d_train_dist = (d_doc.get("split_class_distribution") or {}).get("train") or {}
                    if d_train_dist.get("0", 0) == 0 or d_train_dist.get("1", 0) == 0:
                        d_reasons.append(f"Snapshot {d_snap['version']} training partition lacks both classes (0 and 1)")
                readiness_by_disease[d_key] = {
                    "disease": d_key,
                    "modality": d_info["modality"],
                    "latest_version": d_snap["version"] if d_snap else None,
                    "training_ready": len(d_reasons) == 0,
                    "blocking_reasons": d_reasons,
                }

        return {
            "total": int(counts["total"] or 0),
            "pending_review": int(counts["pending_review"] or 0),
            "under_review": int(counts["under_review"] or 0),
            "approved": int(counts["approved"] or 0),
            "rejected": int(counts["rejected"] or 0),
            "withdrawn": int(counts["withdrawn"] or 0),
            "revision_required": int(counts["revision_required"] or 0),
            "training_eligible": eligible_count,
            "validation_and_testing": int(counts["val_test_approved"] or 0),
            "integrity_failures": integrity_failures,
            "latest_dataset_version": latest_snap["version"] if latest_snap else None,
            "latest_snapshot_invalidated": bool(latest_snap["invalidated"]) if latest_snap else False,
            "training_ready": len(blocking_reasons) == 0,
            "blocking_reasons": blocking_reasons,
            "readiness_by_disease": readiness_by_disease,
            "storage_ready": self.storage_dir.is_dir(),
        }


@lru_cache(maxsize=8)
def _cached_governance_store(db_path: str, storage_dir: str) -> DatasetGovernanceStore:
    return DatasetGovernanceStore(ImageIntakeStore(db_path, storage_dir))


def get_governance_store() -> DatasetGovernanceStore:
    intake = get_image_intake_store()
    return _cached_governance_store(str(intake.db_path), str(intake.storage_dir))


def create_governance_router(store: Optional[DatasetGovernanceStore] = None) -> APIRouter:
    api = APIRouter(prefix="/api/governance", tags=["Dataset governance & review"])

    def db() -> DatasetGovernanceStore:
        return store if store is not None else get_governance_store()

    @api.get("/label-definitions")
    def label_definitions(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return {"definitions": DISEASE_LABEL_DEFINITIONS}

    @api.get("/summary")
    def governance_summary(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().health_summary()

    @api.get("/quality")
    def data_quality(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().data_quality_report()

    @api.get("/history")
    def review_history(
        request: Request,
        intake_id: Optional[str] = Query(default=None),
        limit: int = Query(100, ge=1, le=500),
    ):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().get_history(intake_id=intake_id, limit=limit)

    @api.post("/reviews/{intake_id}")
    def submit_review(intake_id: str, body: ReviewDecisionInput, request: Request):
        principal = require_roles(request, "admin", "reviewer")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().review_image(intake_id, body, actor=actor)

    @api.post("/withdraw/{intake_id}")
    def withdraw_contribution(intake_id: str, body: WithdrawInput, request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().withdraw_image(intake_id, body, actor=actor)

    @api.post("/authorization/{intake_id}/authorize")
    def authorize_research(intake_id: str, body: AuthorizationInput, request: Request):
        principal = require_roles(request, "admin", "reviewer")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().authorize_research_use(intake_id, body, actor=actor)

    @api.post("/authorization/{intake_id}/revoke")
    def revoke_research_authorization(intake_id: str, body: WithdrawInput, request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().revoke_authorization(intake_id, body, actor=actor)

    @api.get("/snapshots")
    def list_snapshots(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().list_snapshots()

    @api.post("/snapshots", status_code=201)
    def create_snapshot(body: SnapshotCreateInput, request: Request):
        principal = require_roles(request, "admin", "reviewer")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().create_snapshot(body, actor=actor)

    @api.get("/snapshots/compare")
    def compare_snapshots(request: Request, base_id: str = Query(...), target_id: str = Query(...)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().compare_snapshots(base_id, target_id)

    @api.get("/snapshots/{snapshot_id}")
    def get_snapshot(snapshot_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().get_snapshot(snapshot_id)

    @api.get("/snapshots/{snapshot_id}/verify")
    def verify_snapshot(snapshot_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().verify_snapshot(snapshot_id)

    @api.get("/snapshots/{snapshot_id}/export")
    def export_snapshot(snapshot_id: str, request: Request):
        require_roles(request, "admin")
        snap = db().get_snapshot(snapshot_id)
        return {
            "schema_version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "intended_use": "Privacy-minimized dataset snapshot manifest; no raw images or PII included",
            "snapshot": snap,
        }

    return api


router = create_governance_router()
