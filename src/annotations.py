"""Local research annotations with transactional storage and split-leakage guards.

Only metadata and pseudonymous identifiers are stored. Authenticated review
records the local application account; it does not certify clinical credentials.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from src.auth import require_roles


class AnnotationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sample_id: str = Field(min_length=1, max_length=128)
    patient_id: str = Field(min_length=1, max_length=128)
    hospital_id: str = Field(min_length=1, max_length=64)
    disease: Literal["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]
    source: Literal["synthetic", "user_image", "dataset_image"]
    split: Literal["train", "validation", "test"]
    reference_label: StrictInt | None = Field(default=None, ge=0, le=1)
    review_status: Literal["draft", "reviewed", "rejected"] = "draft"
    reference_standard: Literal[
        "unverified", "simulation", "dataset_label", "pathology", "radiologist_consensus"
    ] = "unverified"
    notes: str = Field(default="", max_length=2000)
    image_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_reference(self):
        if self.source != "synthetic" and not self.image_sha256:
            raise ValueError("Real-image annotations require image_sha256 for duplicate detection")
        if self.source == "synthetic" and self.reference_standard not in ("unverified", "simulation"):
            raise ValueError("Synthetic data cannot have a clinical reference standard")
        if self.source != "synthetic" and self.reference_standard == "simulation":
            raise ValueError("Real images cannot use a simulation reference standard")
        if self.review_status == "reviewed":
            if self.reference_label is None or self.reference_standard == "unverified":
                raise ValueError("Reviewed annotations require a label and a reference standard")
        return self


class AnnotationUpdate(AnnotationInput):
    revision: int = Field(ge=1)


class AnnotationStore:
    """One SQLite connection per transaction, safe across request threads."""

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS annotations (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    sample_id TEXT NOT NULL,
                    disease TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    split TEXT NOT NULL,
                    image_sha256 TEXT,
                    review_status TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    document TEXT NOT NULL,
                    UNIQUE(source, sample_id, disease)
                );
                CREATE INDEX IF NOT EXISTS annotations_patient ON annotations(patient_id);
                CREATE INDEX IF NOT EXISTS annotations_image ON annotations(image_sha256);
                CREATE TABLE IF NOT EXISTS annotation_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    annotation_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    document TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reference_assignments (
                    kind TEXT NOT NULL,
                    identity TEXT NOT NULL,
                    split TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    PRIMARY KEY(kind,identity)
                );
                PRAGMA user_version=2;
            """)
            # Rebuild immutable reference assignments from the review history,
            # including deleted records, when opening an older metadata store.
            for row in conn.execute("SELECT document FROM annotation_events ORDER BY event_id").fetchall():
                record = json.loads(row["document"])
                if record.get("review_status") == "reviewed":
                    self._reserve_reference(conn, record)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def _guard_split(conn, data, annotation_id=""):
        conflict = conn.execute(
            """SELECT id FROM annotations WHERE id != ? AND split != ?
               AND (patient_id = ? OR (image_sha256 IS NOT NULL AND image_sha256 = ?)) LIMIT 1""",
            (annotation_id, data["split"], data["patient_id"], data["image_sha256"]),
        ).fetchone()
        if conflict:
            raise HTTPException(409, "A patient or identical image already belongs to another split")
        for kind, identity in (("patient", data["patient_id"]), ("image", data["image_sha256"])):
            if not identity:
                continue
            assigned = conn.execute(
                "SELECT split,patient_id FROM reference_assignments WHERE kind=? AND identity=?", (kind, identity)
            ).fetchone()
            if assigned and (assigned["split"] != data["split"] or assigned["patient_id"] != data["patient_id"]):
                raise HTTPException(409, "Reviewed patient/image assignments are retained across revisions and deletion")
        if data["image_sha256"]:
            duplicate = conn.execute(
                """SELECT id FROM annotations WHERE id != ? AND image_sha256 = ?
                   AND (patient_id != ? OR disease = ?) LIMIT 1""",
                (annotation_id, data["image_sha256"], data["patient_id"], data["disease"]),
            ).fetchone()
            if duplicate:
                raise HTTPException(409, "This image already has a patient identity or an annotation for this disease")

    @staticmethod
    def _reserve_reference(conn, record):
        for kind, identity in (("patient", record["patient_id"]), ("image", record.get("image_sha256"))):
            if identity:
                assigned = conn.execute(
                    "SELECT split,patient_id FROM reference_assignments WHERE kind=? AND identity=?", (kind, identity)
                ).fetchone()
                if assigned and (assigned["split"] != record["split"] or assigned["patient_id"] != record["patient_id"]):
                    raise ValueError("Conflicting historical reference assignments require reconciliation")
                conn.execute("INSERT OR IGNORE INTO reference_assignments VALUES(?,?,?,?)",
                             (kind, identity, record["split"], record["patient_id"]))

    @staticmethod
    def _event(conn, record, operation):
        conn.execute(
            "INSERT INTO annotation_events(annotation_id,operation,revision,timestamp,document) VALUES(?,?,?,?,?)",
            (record["id"], operation, record["revision"], datetime.now(timezone.utc).isoformat(), json.dumps(record)),
        )

    def save(self, data: AnnotationInput, annotation_id: str | None = None, revision: int | None = None, *, actor=None):
        fields = data.model_dump(exclude={"revision"})
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            # Serialize duplicate/split/revision checks with the write itself.
            conn.execute("BEGIN IMMEDIATE")
            old = None
            if annotation_id:
                row = conn.execute("SELECT document FROM annotations WHERE id=?", (annotation_id,)).fetchone()
                if not row:
                    raise HTTPException(404, "Annotation not found")
                old = json.loads(row["document"])
                if old["revision"] != revision:
                    raise HTTPException(409, "Annotation changed; reload before saving")
            if actor and actor.get("role") == "researcher" and (
                    fields["review_status"] != "draft" or (old and old["review_status"] != "draft")):
                raise HTTPException(403, "Researchers can create or edit draft annotations only")
            record = {
                **fields, "id": annotation_id or str(uuid4()),
                "revision": old["revision"] + 1 if old else 1,
                "created_at": old["created_at"] if old else now, "updated_at": now,
                "created_by": old.get("created_by") if old else actor, "updated_by": actor,
                "reviewed_by": actor if fields["review_status"] == "reviewed" else None,
                "reviewer_authenticated": bool(actor and actor.get("authenticated") and fields["review_status"] == "reviewed"),
            }
            self._guard_split(conn, record, record["id"])
            if record["review_status"] == "reviewed":
                self._reserve_reference(conn, record)
            try:
                conn.execute(
                    """INSERT INTO annotations VALUES(?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET source=excluded.source,sample_id=excluded.sample_id,
                       disease=excluded.disease,patient_id=excluded.patient_id,split=excluded.split,
                       image_sha256=excluded.image_sha256,review_status=excluded.review_status,
                       revision=excluded.revision,document=excluded.document""",
                    (record["id"], record["source"], record["sample_id"], record["disease"],
                     record["patient_id"], record["split"], record["image_sha256"], record["review_status"],
                     record["revision"], json.dumps(record)),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "This sample and disease already have an annotation; update it instead") from exc
            self._event(conn, record, "update" if old else "create")
        return record

    def list(self, limit=50, offset=0, reviewed_only=False):
        where = "WHERE review_status='reviewed'" if reviewed_only else ""
        with self.connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM annotations {where}").fetchone()[0]
            rows = conn.execute(
                f"SELECT document FROM annotations {where} ORDER BY id LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
        return {"items": [json.loads(row["document"]) for row in rows], "total": total}

    def export(self):
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT document FROM annotations WHERE review_status='reviewed' ORDER BY id"
            ).fetchall()
        items = [json.loads(row["document"]) for row in rows]
        authenticated_count = sum(item.get("reviewer_authenticated") is True for item in items)
        return {
            "schema_version": 1, "exported_at": datetime.now(timezone.utc).isoformat(),
            "reviewer_authenticated": bool(items) and authenticated_count == len(items),
            "authenticated_review_count": authenticated_count, "unauthenticated_review_count": len(items) - authenticated_count,
            "reviewer_identity_scope": "local_application_account; clinical credentials are not verified",
            "intended_use": "Local research metadata; labels require independent quality assessment",
            "items": items, "total": len(rows),
        }

    def get(self, annotation_id):
        with self.connect() as conn:
            row = conn.execute("SELECT document FROM annotations WHERE id=?", (annotation_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Annotation not found")
        return json.loads(row["document"])

    def history(self, annotation_id):
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT operation,revision,timestamp,document FROM annotation_events WHERE annotation_id=? ORDER BY event_id",
                (annotation_id,),
            ).fetchall()
        if not rows:
            raise HTTPException(404, "Annotation not found")
        items = []
        for row in rows:
            document = json.loads(row["document"])
            actor = document.get("deleted_by") if row["operation"] == "delete" else document.get("updated_by")
            items.append({**dict(row), "document": document, "actor": actor})
        return {"items": items}

    def delete(self, annotation_id, revision, *, actor=None):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT document FROM annotations WHERE id=?", (annotation_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Annotation not found")
            record = json.loads(row["document"])
            if record["revision"] != revision:
                raise HTTPException(409, "Annotation changed; reload before deleting")
            self._event(conn, {**record, "revision": revision + 1, "deleted_by": actor}, "delete")
            conn.execute("DELETE FROM annotations WHERE id=?", (annotation_id,))
        return {"deleted": True, "id": annotation_id}


@lru_cache(maxsize=8)
def _cached_store(path: str):
    return AnnotationStore(path)


def get_annotation_store():
    default = Path(__file__).resolve().parents[1] / "data" / "blockmed.sqlite3"
    return _cached_store(str(Path(os.environ.get("BLOCKMED_DB_PATH", default)).resolve()))


def create_annotation_router(store: AnnotationStore | None = None):
    api = APIRouter(prefix="/api/annotations", tags=["Research annotations"])

    def db():
        return store if store is not None else get_annotation_store()

    @api.get("")
    def list_annotations(request: Request, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().list(limit, offset)

    @api.post("", status_code=201)
    def create_annotation(body: AnnotationInput, request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        if principal["role"] == "researcher" and body.review_status != "draft":
            raise HTTPException(403, "A reviewer or administrator must review reference labels")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().save(body, actor=actor)

    @api.get("/export")
    def export_annotations(request: Request):
        require_roles(request, "admin")
        return db().export()

    @api.get("/{annotation_id}")
    def get_annotation(annotation_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().get(annotation_id)

    @api.get("/{annotation_id}/history")
    def annotation_history(annotation_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().history(annotation_id)

    @api.put("/{annotation_id}")
    def update_annotation(annotation_id: str, body: AnnotationUpdate, request: Request):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        if principal["role"] == "researcher" and (body.review_status != "draft" or db().get(annotation_id)["review_status"] != "draft"):
            raise HTTPException(403, "Researchers can edit draft annotations only")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().save(body, annotation_id, body.revision, actor=actor)

    @api.delete("/{annotation_id}")
    def delete_annotation(annotation_id: str, request: Request, revision: int = Query(ge=1)):
        principal = require_roles(request, "admin")
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return db().delete(annotation_id, revision, actor=actor)

    return api


router = create_annotation_router()
