"""Idempotent one-time audit outbox for Phase 2 on-chain proof recording.

Guarantees that each finalized event (submission, review, approval) is hashed
with SHA-256 using only non-identifying metadata and can be recorded at most
once per event_id. Raw patient images and personal identifiers are rejected.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

FORBIDDEN_KEYS = frozenset({
    "image",
    "image_bytes",
    "pixels",
    "patient_name",
    "name",
    "email",
    "phone",
    "address",
    "ssn",
    "raw_data",
})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_audit_hash(event_id: str, event_type: str, metadata: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 digest of non-identifying audit metadata."""
    lowered = {k.lower() for k in metadata}
    forbidden_found = sorted(lowered & FORBIDDEN_KEYS)
    if forbidden_found:
        raise ValueError(f"Refusing to hash forbidden fields on-chain: {', '.join(forbidden_found)}")
    canonical = json.dumps(
        {"event_id": event_id, "event_type": event_type, "metadata": metadata},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditOutbox:
    """SQLite-backed one-time audit ledger outbox."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_outbox (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    hospital_id TEXT,
                    payload_hash TEXT NOT NULL,
                    actor_role TEXT,
                    tx_hash TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def record_once(
        self,
        *,
        event_id: str,
        event_type: str,
        metadata: dict[str, Any],
        hospital_id: Optional[str] = None,
        actor_role: Optional[str] = None,
        tx_hash: Optional[str] = None,
    ) -> dict[str, Any]:
        """Record an audit proof once. Rejects duplicate event_id writes."""
        clean_id = (event_id or "").strip()
        if not clean_id:
            raise ValueError("event_id is required")
        digest = compute_audit_hash(clean_id, event_type, metadata)
        now = _utc_now_iso()
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO audit_outbox (
                        event_id, event_type, hospital_id, payload_hash,
                        actor_role, tx_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_id, event_type, hospital_id, digest, actor_role, tx_hash, now),
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"Audit event '{clean_id}' was already recorded") from None
        return {
            "event_id": clean_id,
            "event_type": event_type,
            "hospital_id": hospital_id,
            "payload_hash": digest,
            "actor_role": actor_role,
            "tx_hash": tx_hash,
            "created_at": now,
        }

    def list_events(self, *, hospital_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if hospital_id:
                rows = conn.execute(
                    "SELECT * FROM audit_outbox WHERE hospital_id = ? ORDER BY created_at DESC LIMIT ?",
                    (hospital_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_outbox ORDER BY created_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [dict(r) for r in rows]
