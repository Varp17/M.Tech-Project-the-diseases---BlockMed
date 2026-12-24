"""Local research image intake with validation, duplicate detection, and provenance.

Stores scrubbed research images on disk and persists pending_review metadata
in SQLite. Inference-only uploads do not enter this intake store, and ingested
images remain ineligible for training until an independent review milestone.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Literal, Optional
from uuid import uuid4
import warnings

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from starlette.concurrency import run_in_threadpool

from src.auth import require_roles


MAX_INTAKE_BYTES = 10 * 1024 * 1024
MAX_INTAKE_PIXELS = 16_000_000
MIN_INTAKE_DIMENSION = 16
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MODALITY_DISEASES = {
    "oncology": {"breast_cancer"},
    "pulmonary": {"tuberculosis", "pneumonia"},
    "dermatology": {"melanoma"},
}
PSEUDONYM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
INTAKE_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class IntakeMetadataInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    modality: Literal["oncology", "pulmonary", "dermatology"]
    disease: Literal["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]
    patient_id: str = Field(min_length=1, max_length=128)
    hospital_id: str = Field(min_length=1, max_length=64)
    source: Literal["user_image", "dataset_image"] = "user_image"
    split: Literal["train", "validation", "test"] = "train"
    dataset_name: str = Field(default="", max_length=128)
    notes: str = Field(default="", max_length=2000)

    @field_validator("patient_id", "hospital_id")
    @classmethod
    def validate_pseudonym(cls, value: str) -> str:
        if not PSEUDONYM_RE.fullmatch(value):
            raise ValueError("Use pseudonymous letters, digits, dots, underscores, or hyphens only")
        return value

    @model_validator(mode="after")
    def validate_modality_disease(self):
        if self.disease not in MODALITY_DISEASES.get(self.modality, set()):
            raise ValueError("Disease does not match the selected modality")
        return self


async def read_bounded_intake_upload(file: UploadFile) -> bytes:
    """Read an uploaded image while strictly enforcing the 10 MiB limit."""
    try:
        if file.size is not None and file.size > MAX_INTAKE_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MiB upload limit")
        chunks, size = [], 0
        while chunk := await file.read(65536):
            size += len(chunk)
            if size > MAX_INTAKE_BYTES:
                raise HTTPException(status_code=413, detail="File exceeds the 10 MiB upload limit")
            chunks.append(chunk)
        if not size:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        return b"".join(chunks)
    finally:
        await file.close()


def validate_and_scrub_intake_image(content: bytes) -> dict:
    """Validate format/size/decodability and return EXIF-scrubbed PNG bytes + hashes."""
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_INTAKE_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MiB upload limit")

    image_sha256 = hashlib.sha256(content).hexdigest()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as probe:
                detected_format = probe.format
                if detected_format not in ALLOWED_IMAGE_FORMATS:
                    raise HTTPException(status_code=415, detail="Supported image formats: JPEG, PNG, WebP")
                if probe.width < MIN_INTAKE_DIMENSION or probe.height < MIN_INTAKE_DIMENSION:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Image dimensions must be at least {MIN_INTAKE_DIMENSION}x{MIN_INTAKE_DIMENSION} pixels",
                    )
                if probe.width * probe.height > MAX_INTAKE_PIXELS:
                    raise HTTPException(status_code=413, detail="Image exceeds the 16 megapixel limit")
                probe.verify()

            with Image.open(io.BytesIO(content)) as decoded:
                normalized = ImageOps.exif_transpose(decoded).convert("RGB")
                width, height = normalized.size
                if width < MIN_INTAKE_DIMENSION or height < MIN_INTAKE_DIMENSION:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Image dimensions must be at least {MIN_INTAKE_DIMENSION}x{MIN_INTAKE_DIMENSION} pixels",
                    )
                if width * height > MAX_INTAKE_PIXELS:
                    raise HTTPException(status_code=413, detail="Image exceeds the 16 megapixel limit")
                pixel_sha256 = hashlib.sha256(normalized.tobytes()).hexdigest()
                out = io.BytesIO()
                # Re-save as clean RGB PNG without EXIF or text metadata chunks.
                normalized.save(out, format="PNG")
                scrubbed_bytes = out.getvalue()
    except HTTPException:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(status_code=413, detail="Image dimensions exceed the decode limit")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(status_code=400, detail="File is not a decodable JPEG, PNG, or WebP image")

    return {
        "image_sha256": image_sha256,
        "pixel_sha256": pixel_sha256,
        "stored_sha256": hashlib.sha256(scrubbed_bytes).hexdigest(),
        "scrubbed_bytes": scrubbed_bytes,
        "byte_size": len(content),
        "stored_byte_size": len(scrubbed_bytes),
        "detected_format": detected_format,
        "width": width,
        "height": height,
    }


def _safe_filename(filename: Optional[str]) -> str:
    base = Path(filename or "upload.png").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return (cleaned or "upload.png")[:128]


def _atomic_write_bytes(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".intake-", suffix=".tmp", dir=str(destination.parent))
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


class ImageIntakeStore:
    """Transactional SQLite metadata + local scrubbed-PNG storage for research image intake."""

    def __init__(self, db_path: str | Path, storage_dir: str | Path | None = None):
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        resolved_storage = storage_dir if storage_dir is not None else (self.db_path.parent / "research_intake_images")
        self.storage_dir = Path(resolved_storage).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS image_intake (
                    id TEXT PRIMARY KEY,
                    image_sha256 TEXT NOT NULL UNIQUE,
                    pixel_sha256 TEXT NOT NULL,
                    stored_sha256 TEXT NOT NULL,
                    stored_filename TEXT NOT NULL UNIQUE,
                    patient_id TEXT NOT NULL,
                    hospital_id TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    disease TEXT NOT NULL,
                    source TEXT NOT NULL,
                    split TEXT NOT NULL,
                    review_status TEXT NOT NULL,
                    training_eligible INTEGER NOT NULL DEFAULT 0,
                    submitted_at TEXT NOT NULL,
                    document TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS intake_pixel ON image_intake(pixel_sha256);
                CREATE INDEX IF NOT EXISTS intake_patient ON image_intake(patient_id);
                CREATE INDEX IF NOT EXISTS intake_review ON image_intake(review_status);
                CREATE INDEX IF NOT EXISTS intake_submitted ON image_intake(submitted_at);
                CREATE TABLE IF NOT EXISTS image_intake_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    intake_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    document TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def ingest(
        self,
        content: bytes,
        metadata: IntakeMetadataInput,
        *,
        original_filename: Optional[str] = None,
        content_type: Optional[str] = None,
        actor: Optional[dict] = None,
    ) -> dict:
        inspected = validate_and_scrub_intake_image(content)
        intake_id = str(uuid4())
        stored_filename = f"{intake_id}.png"
        target_path = (self.storage_dir / stored_filename).resolve()
        if target_path.parent != self.storage_dir:
            raise HTTPException(status_code=400, detail="Invalid intake storage path")

        now = datetime.now(timezone.utc).isoformat()
        safe_name = _safe_filename(original_filename)
        actor_info = actor or {"id": "unknown", "username": "unknown", "role": "unknown", "authenticated": False}

        record = {
            "id": intake_id,
            "sample_id": f"intake-{inspected['image_sha256'][:24]}",
            "patient_id": metadata.patient_id,
            "hospital_id": metadata.hospital_id,
            "modality": metadata.modality,
            "disease": metadata.disease,
            "source": metadata.source,
            "dataset_name": metadata.dataset_name or ("Public benchmark" if metadata.source == "dataset_image" else "Local site contribution"),
            "split": metadata.split,
            "review_status": "pending_review",
            "training_eligible": False,
            "intake_scope": "research_dataset_intake",
            "inference_only": False,
            "image_sha256": inspected["image_sha256"],
            "pixel_sha256": inspected["pixel_sha256"],
            "stored_sha256": inspected["stored_sha256"],
            "stored_filename": stored_filename,
            "original_filename": safe_name,
            "content_type": content_type or "application/octet-stream",
            "detected_format": inspected["detected_format"],
            "width": inspected["width"],
            "height": inspected["height"],
            "byte_size": inspected["byte_size"],
            "stored_byte_size": inspected["stored_byte_size"],
            "exif_stripped": True,
            "notes": metadata.notes,
            "submitted_by": actor_info,
            "submitted_at": now,
            "research_authorization": {
                "status": "pending",
                "source": "pending_explicit_authorization",
                "evidence": "",
                "authorized_by": None,
                "authorized_at": None,
                "revoked_at": None,
                "revocation_reason": "",
            },
            "provenance": {
                "pipeline": "local_research_image_intake_v1",
                "clinical_use": False,
                "training_eligible": False,
                "review_required_before_training": True,
                "inference_only_excluded": True,
                "exif_stripped": True,
                "image_sha256": inspected["image_sha256"],
                "pixel_sha256": inspected["pixel_sha256"],
                "stored_sha256": inspected["stored_sha256"],
                "submitted_by": actor_info,
                "submitted_at": now,
            },
        }

        wrote_file = False
        try:
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                duplicate = conn.execute(
                    """SELECT id, review_status, disease, split FROM image_intake
                       WHERE image_sha256 = ? OR pixel_sha256 = ? LIMIT 1""",
                    (inspected["image_sha256"], inspected["pixel_sha256"]),
                ).fetchone()
                if duplicate:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Duplicate image rejected: matches existing intake record {duplicate['id']} "
                            f"({duplicate['disease']}, {duplicate['split']}, {duplicate['review_status']})"
                        ),
                    )

                split_conflict = conn.execute(
                    "SELECT id, split FROM image_intake WHERE patient_id = ? AND split != ? LIMIT 1",
                    (metadata.patient_id, metadata.split),
                ).fetchone()
                if split_conflict:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Patient pseudonym {metadata.patient_id} already belongs to split '{split_conflict['split']}'",
                    )

                has_refs = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reference_assignments'"
                ).fetchone()
                if has_refs:
                    assigned = conn.execute(
                        "SELECT split, patient_id FROM reference_assignments WHERE kind='patient' AND identity=?",
                        (metadata.patient_id,),
                    ).fetchone()
                    if assigned and assigned["split"] != metadata.split:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Patient pseudonym {metadata.patient_id} is anchored to split '{assigned['split']}'",
                        )

                if metadata.split == "train":
                    from src.dataset_governance import check_public_holdout_for_intake
                    holdout_err = check_public_holdout_for_intake(inspected["pixel_sha256"], metadata.source)
                    if holdout_err:
                        raise HTTPException(status_code=409, detail=holdout_err)

                _atomic_write_bytes(target_path, inspected["scrubbed_bytes"])
                wrote_file = True

                conn.execute(
                    """INSERT INTO image_intake (
                        id, image_sha256, pixel_sha256, stored_sha256, stored_filename,
                        patient_id, hospital_id, modality, disease, source, split,
                        review_status, training_eligible, submitted_at, document
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record["id"],
                        record["image_sha256"],
                        record["pixel_sha256"],
                        record["stored_sha256"],
                        record["stored_filename"],
                        record["patient_id"],
                        record["hospital_id"],
                        record["modality"],
                        record["disease"],
                        record["source"],
                        record["split"],
                        record["review_status"],
                        0,
                        record["submitted_at"],
                        json.dumps(record),
                    ),
                )
                conn.execute(
                    "INSERT INTO image_intake_events (intake_id, operation, timestamp, document) VALUES (?, ?, ?, ?)",
                    (record["id"], "intake_create", now, json.dumps(record)),
                )
        except Exception:
            if wrote_file and target_path.exists():
                try:
                    target_path.unlink()
                except OSError:
                    pass
            raise

        return record

    def summary(self) -> dict:
        with self.connect() as conn:
            row = conn.execute(
                """SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN review_status = 'pending_review' THEN 1 ELSE 0 END) AS pending_review,
                    SUM(CASE WHEN training_eligible = 1 THEN 1 ELSE 0 END) AS training_eligible
                   FROM image_intake"""
            ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "pending_review": int(row["pending_review"] or 0),
            "training_eligible": int(row["training_eligible"] or 0),
            "storage_ready": self.storage_dir.is_dir(),
        }

    def list(
        self,
        limit: int = 50,
        offset: int = 0,
        review_status: Optional[str] = None,
        disease: Optional[str] = None,
    ) -> dict:
        clauses, params = [], []
        if review_status:
            clauses.append("review_status = ?")
            params.append(review_status)
        if disease:
            clauses.append("disease = ?")
            params.append(disease)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM image_intake {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT document FROM image_intake {where} ORDER BY submitted_at DESC, id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return {
            "items": [json.loads(row["document"]) for row in rows],
            "total": int(total),
            "summary": self.summary(),
        }

    def get(self, intake_id: str) -> dict:
        if not INTAKE_ID_RE.fullmatch(intake_id):
            raise HTTPException(status_code=404, detail="Intake record not found")
        with self.connect() as conn:
            row = conn.execute("SELECT document FROM image_intake WHERE id = ?", (intake_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Intake record not found")
        return json.loads(row["document"])

    def read_stored_image(self, intake_id: str) -> bytes:
        record = self.get(intake_id)
        target_path = (self.storage_dir / record["stored_filename"]).resolve()
        if target_path.parent != self.storage_dir or not target_path.is_file():
            raise HTTPException(status_code=404, detail="Stored image file is missing from intake storage")
        data = target_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != record["stored_sha256"]:
            raise HTTPException(status_code=500, detail="Stored image integrity verification failed")
        return data


@lru_cache(maxsize=8)
def _cached_intake_store(db_path: str, storage_dir: str) -> ImageIntakeStore:
    return ImageIntakeStore(db_path, storage_dir)


def get_image_intake_store() -> ImageIntakeStore:
    default_db = Path(__file__).resolve().parents[1] / "data" / "blockmed.sqlite3"
    resolved_db = Path(os.environ.get("BLOCKMED_DB_PATH", default_db)).resolve()
    default_storage = resolved_db.parent / "research_intake_images"
    resolved_storage = Path(os.environ.get("BLOCKMED_INTAKE_DIR", default_storage)).resolve()
    return _cached_intake_store(str(resolved_db), str(resolved_storage))


def create_intake_router(store: Optional[ImageIntakeStore] = None) -> APIRouter:
    api = APIRouter(prefix="/api/intake", tags=["Research image intake"])

    def db() -> ImageIntakeStore:
        return store if store is not None else get_image_intake_store()

    @api.get("/images")
    def list_intake_images(
        request: Request,
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        review_status: Optional[
            Literal["pending_review", "under_review", "approved", "rejected", "revision_required", "withdrawn"]
        ] = Query(default=None),
        disease: Optional[Literal["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]] = Query(default=None),
    ):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().list(limit=limit, offset=offset, review_status=review_status, disease=disease)

    @api.post("/images", status_code=201)
    async def submit_intake_image(
        request: Request,
        file: UploadFile = File(...),
        modality: str = Form("oncology"),
        disease: str = Form(...),
        patient_id: str = Form(...),
        hospital_id: str = Form(...),
        source: str = Form("user_image"),
        split: str = Form("train"),
        dataset_name: str = Form(""),
        notes: str = Form(""),
    ):
        principal = require_roles(request, "admin", "reviewer", "researcher")
        try:
            metadata = IntakeMetadataInput(
                modality=modality,
                disease=disease,
                patient_id=patient_id,
                hospital_id=hospital_id,
                source=source,
                split=split,
                dataset_name=dataset_name,
                notes=notes,
            )
        except ValidationError as error:
            messages = "; ".join(item.get("msg", "Invalid input") for item in error.errors())
            raise HTTPException(status_code=422, detail=messages or "Invalid intake metadata")

        content = await read_bounded_intake_upload(file)
        actor = {key: principal[key] for key in ("id", "username", "role", "authenticated")}
        return await run_in_threadpool(
            lambda: db().ingest(
                content,
                metadata,
                original_filename=file.filename,
                content_type=file.content_type,
                actor=actor,
            )
        )

    @api.get("/images/{intake_id}")
    def get_intake_image(intake_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return db().get(intake_id)

    @api.get("/images/{intake_id}/image")
    def download_intake_image(intake_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        data = db().read_stored_image(intake_id)
        return Response(
            content=data,
            media_type="image/png",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    return api


router = create_intake_router()
