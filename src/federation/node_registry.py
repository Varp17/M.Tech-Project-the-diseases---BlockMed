"""Persistent SQLite coordinator registry for independent research nodes."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException

from src.federation.configuration import (
    DEFAULT_FEDERATION_ROOT,
    DEFAULT_OFFLINE_THRESHOLD_S,
    DEFAULT_STALE_THRESHOLD_S,
)
from src.federation.credential_store import FederationCredentialStore
from src.federation.schemas import NodeHeartbeatInput, NodeRegisterInput


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def default_federation_db_path() -> Path:
    configured = os.environ.get("BLOCKMED_FEDERATION_DB", "").strip()
    if configured:
        p = Path(configured).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    db_dir = DEFAULT_FEDERATION_ROOT / "coordinator"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "federation.db"


class FederationNodeRegistry:
    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        *,
        stale_threshold_s: float = DEFAULT_STALE_THRESHOLD_S,
        offline_threshold_s: float = DEFAULT_OFFLINE_THRESHOLD_S,
    ):
        self.db_path = (
            Path(db_path).resolve() if db_path else default_federation_db_path()
        )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.stale_threshold_s = float(stale_threshold_s)
        self.offline_threshold_s = float(offline_threshold_s)
        self.store = FederationCredentialStore(self.db_path.parent / "callback_tokens")
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS federation_nodes (
                    node_id TEXT PRIMARY KEY,
                    site_name TEXT NOT NULL,
                    host TEXT NOT NULL,
                    port INTEGER NOT NULL,
                    software_version TEXT NOT NULL,
                    supported_tasks_json TEXT NOT NULL,
                    token_sha256 TEXT NOT NULL,
                    approved INTEGER NOT NULL DEFAULT 0,
                    suspended INTEGER NOT NULL DEFAULT 0,
                    last_state TEXT NOT NULL,
                    registered_at TEXT NOT NULL,
                    last_heartbeat_at TEXT,
                    last_health_check_at TEXT,
                    health_reachable INTEGER,
                    health_latency_ms REAL,
                    current_model_id TEXT,
                    resources_json TEXT NOT NULL,
                    last_error TEXT
                )
                """
            )
            existing_cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(federation_nodes)").fetchall()
            }
            for col_def in (
                "credential_issue TEXT",
                "last_callback_success TEXT",
                "callback_hash TEXT",
                "pending_hash TEXT",
                "revoked_at TEXT",
                "credential_version INTEGER DEFAULT 1",
                "last_health_check_at TEXT",
                "health_reachable INTEGER",
                "health_latency_ms REAL",
            ):
                col_name = col_def.split()[0]
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE federation_nodes ADD COLUMN {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS federation_events (
                    id TEXT PRIMARY KEY,
                    node_id TEXT,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS federation_invitations (
                    id TEXT PRIMARY KEY,
                    node_id TEXT NOT NULL,
                    token_sha256 TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    revoked_at TEXT,
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            existing_inv_cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(federation_invitations)").fetchall()
            }
            for col_def in (
                "display_name TEXT",
                "location TEXT",
                "endpoint_url TEXT",
                "contact_name TEXT",
                "contact_phone TEXT",
            ):
                col_name = col_def.split()[0]
                if col_name not in existing_inv_cols:
                    conn.execute(f"ALTER TABLE federation_invitations ADD COLUMN {col_def}")

    def _log_event(
        self,
        conn: sqlite3.Connection,
        node_id: Optional[str],
        event_type: str,
        actor: str,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO federation_events (id, node_id, event_type, actor, details_json, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                node_id,
                event_type,
                actor,
                json.dumps(details or {}),
                _utc_now().isoformat(),
            ),
        )

    def _compute_state(self, row: sqlite3.Row) -> str:
        if row["revoked_at"]:
            return "CREDENTIAL_REVOKED"
        if row["suspended"]:
            return "SUSPENDED"
        if not row["approved"]:
            return "PENDING_APPROVAL"
        last_hb = row["last_heartbeat_at"]
        if not last_hb:
            return "OFFLINE"
        try:
            age_s = (_utc_now() - datetime.fromisoformat(last_hb)).total_seconds()
        except ValueError:
            return "ERROR"
        if age_s >= self.offline_threshold_s:
            return "OFFLINE"
        if age_s >= self.stale_threshold_s:
            return "STALE"
        if "health_reachable" in row.keys():
            hr = row["health_reachable"]
            if row["credential_issue"]:
                return row["credential_issue"]
            if hr == 0:
                return "DEGRADED"
            if hr is None:
                return "VERIFYING"
            last_hc = (
                row["last_health_check_at"]
                if "last_health_check_at" in row.keys()
                else None
            )
            if last_hc:
                try:
                    hc_age_s = (
                        _utc_now() - datetime.fromisoformat(last_hc)
                    ).total_seconds()
                    if hc_age_s >= self.offline_threshold_s:
                        return "STALE"
                except ValueError:
                    return "ERROR"
        return row["last_state"] or "ONLINE"

    def _row_to_public(self, row: sqlite3.Row) -> dict[str, Any]:
        last_hb = row["last_heartbeat_at"]
        age_s = None
        if last_hb:
            try:
                age_s = round(
                    max(
                        0.0,
                        (_utc_now() - datetime.fromisoformat(last_hb)).total_seconds(),
                    ),
                    2,
                )
            except ValueError:
                age_s = None
        return {
            "node_id": row["node_id"],
            "credential_version": row["credential_version"],
            "last_callback_success": row["last_callback_success"],
            "credential_issue": row["credential_issue"],
            "credential_status": "CREDENTIAL_REVOKED"
            if row["revoked_at"]
            else (
                "ROTATION_PENDING"
                if row["pending_hash"]
                else (row["credential_issue"] or "ACTIVE")
            ),
            "site_name": row["site_name"],
            "host": row["host"],
            "port": row["port"],
            "software_version": row["software_version"],
            "supported_tasks": json.loads(row["supported_tasks_json"]),
            "approved": bool(row["approved"]),
            "suspended": bool(row["suspended"]),
            "connection_state": self._compute_state(row),
            "registered_at": row["registered_at"],
            "last_heartbeat_at": last_hb,
            "heartbeat_age_s": age_s,
            "last_health_check_at": row["last_health_check_at"]
            if "last_health_check_at" in row.keys()
            else None,
            "health_reachable": bool(row["health_reachable"])
            if (
                "health_reachable" in row.keys() and row["health_reachable"] is not None
            )
            else None,
            "health_latency_ms": row["health_latency_ms"]
            if "health_latency_ms" in row.keys()
            else None,
            "current_model_id": row["current_model_id"],
            "resources": json.loads(row["resources_json"]),
            "last_error": row["last_error"],
        }

    def create_invitation(
        self,
        node_id: str,
        *,
        actor: str,
        ttl_seconds: int = 900,
        display_name: Optional[str] = None,
        location: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        contact_name: Optional[str] = None,
        contact_phone: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a single-use, node-bound, short-lived enrollment invitation."""
        from datetime import timedelta

        token = secrets.token_urlsafe(32)
        now = _utc_now()
        expires = now + timedelta(seconds=max(60, min(86400, ttl_seconds)))
        inv_id = str(uuid.uuid4())
        profile = {
            "display_name": (display_name or "").strip()[:120] or None,
            "location": (location or "").strip()[:120] or None,
            "endpoint_url": (endpoint_url or "").strip()[:240] or None,
            "contact_name": (contact_name or "").strip()[:120] or None,
            "contact_phone": (contact_phone or "").strip()[:40] or None,
        }
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO federation_invitations (
                    id, node_id, token_sha256, expires_at, created_by, created_at,
                    display_name, location, endpoint_url, contact_name, contact_phone
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    inv_id,
                    node_id,
                    _hash_token(token),
                    expires.isoformat(),
                    actor,
                    now.isoformat(),
                    profile["display_name"],
                    profile["location"],
                    profile["endpoint_url"],
                    profile["contact_name"],
                    profile["contact_phone"],
                ),
            )
            self._log_event(
                conn,
                node_id,
                "invitation_created",
                actor,
                {
                    "invitation_id": inv_id,
                    "expires_at": expires.isoformat(),
                    **{k: v for k, v in profile.items() if v is not None},
                },
            )
        return {
            "invitation_id": inv_id,
            "node_id": node_id,
            "expires_at": expires.isoformat(),
            **profile,
            # Returned ONCE; never stored in plaintext.
            "enrollment_token": token,
        }

    def register_node(
        self,
        body: NodeRegisterInput,
        *,
        enrollment_token: Optional[str] = None,
        require_invitation: bool = False,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT revoked_at FROM federation_nodes WHERE node_id = ?",
                (body.node_id,),
            ).fetchone()
            if existing is not None and existing["revoked_at"] and enrollment_token:
                conn.execute(
                    "DELETE FROM federation_nodes WHERE node_id=?", (body.node_id,)
                )
                existing = None
            if existing is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Node ID '{body.node_id}' is already registered",
                )
            if require_invitation or enrollment_token is not None:
                if not enrollment_token:
                    raise HTTPException(
                        status_code=401,
                        detail="Enrollment invitation token is required",
                    )
                tok_hash = _hash_token(enrollment_token)
                inv = conn.execute(
                    "SELECT * FROM federation_invitations WHERE token_sha256 = ?",
                    (tok_hash,),
                ).fetchone()
                if not inv:
                    raise HTTPException(
                        status_code=401, detail="Invalid enrollment invitation token"
                    )
                if inv["node_id"] != body.node_id:
                    raise HTTPException(
                        status_code=403,
                        detail="Enrollment token is not valid for this node_id",
                    )
                if inv["revoked_at"] is not None:
                    raise HTTPException(
                        status_code=403, detail="Enrollment invitation has been revoked"
                    )
                if inv["used_at"] is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="Enrollment invitation has already been redeemed",
                    )
                if _utc_now() > datetime.fromisoformat(inv["expires_at"]):
                    raise HTTPException(
                        status_code=401, detail="Enrollment invitation has expired"
                    )
                conn.execute(
                    "UPDATE federation_invitations SET used_at = ? WHERE id = ?",
                    (_utc_now().isoformat(), inv["id"]),
                )
            machine_token = secrets.token_urlsafe(32)
            callback = secrets.token_urlsafe(32)
            self.store.save(body.node_id, "callback-" + _hash_token(callback), callback)
            now_iso = _utc_now().isoformat()
            conn.execute(
                """
                INSERT INTO federation_nodes (
                    node_id, site_name, host, port, software_version, supported_tasks_json,
                    token_sha256, approved, suspended, last_state, registered_at,
                    last_heartbeat_at, current_model_id, resources_json, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 'PENDING_APPROVAL', ?, ?, ?, ?, NULL)
                """,
                (
                    body.node_id,
                    body.site_name,
                    body.host,
                    body.port,
                    body.software_version,
                    json.dumps(body.supported_tasks),
                    _hash_token(machine_token),
                    now_iso,
                    now_iso,
                    body.current_model_id,
                    json.dumps(body.resources.model_dump()),
                ),
            )
            conn.execute(
                "UPDATE federation_nodes SET callback_hash=? WHERE node_id=?",
                (_hash_token(callback), body.node_id),
            )
            self._log_event(
                conn,
                body.node_id,
                "node_registered",
                body.node_id,
                {
                    "site_name": body.site_name,
                    "host": body.host,
                    "port": body.port,
                    "invited": bool(enrollment_token),
                },
            )
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (body.node_id,)
            ).fetchone()
        return {
            "node": self._row_to_public(row),
            # Returned ONCE at initial registration; never stored in plaintext or returned again.
            "node_token": machine_token,
            "callback_token": callback,
        }

    def verify_node_token(self, node_id: str, token: Optional[str]) -> None:
        if not token:
            raise HTTPException(
                status_code=401, detail="Missing node authentication token"
            )
        with self.connect() as conn:
            row = conn.execute(
                "SELECT token_sha256 FROM federation_nodes WHERE node_id = ?",
                (node_id,),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Unknown node '{node_id}'")
        if not row["token_sha256"] or not secrets.compare_digest(
            row["token_sha256"], _hash_token(token)
        ):
            raise HTTPException(
                status_code=401, detail="Invalid node authentication token"
            )

    def approve_node(
        self, node_id: str, *, actor: str, reason: str = ""
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail=f"Node '{node_id}' not found"
                )
            if row["revoked_at"] or row["suspended"]:
                raise HTTPException(409, "Hospital unavailable")
            conn.execute(
                "UPDATE federation_nodes SET approved = 1, suspended = 0, last_state = 'ONLINE' WHERE node_id = ?",
                (node_id,),
            )
            self._log_event(conn, node_id, "node_approved", actor, {"reason": reason})
            updated = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        return self._row_to_public(updated)

    def suspend_node(
        self, node_id: str, *, actor: str, reason: str = ""
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail=f"Node '{node_id}' not found"
                )
            conn.execute(
                "UPDATE federation_nodes SET suspended = 1, last_state = 'SUSPENDED' WHERE node_id = ?",
                (node_id,),
            )
            self._log_event(conn, node_id, "node_suspended", actor, {"reason": reason})
            updated = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        return self._row_to_public(updated)

    def resume_node(
        self, node_id: str, *, actor: str, reason: str = ""
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail=f"Node '{node_id}' not found"
                )
            if row["revoked_at"]:
                raise HTTPException(409, "CREDENTIAL_REVOKED")
            new_state = "ONLINE" if row["approved"] else "PENDING_APPROVAL"
            conn.execute(
                "UPDATE federation_nodes SET suspended = 0, last_state = ? WHERE node_id = ?",
                (new_state, node_id),
            )
            self._log_event(conn, node_id, "node_resumed", actor, {"reason": reason})
            updated = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        return self._row_to_public(updated)

    def change_credential(self, node_id, action, actor):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id=?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Unknown hospital")
            if action == "revoke":
                now = _utc_now().isoformat()
                conn.execute(
                    """UPDATE federation_nodes SET revoked_at=?,approved=0,token_sha256='',
                    callback_hash=NULL,pending_hash=NULL,health_reachable=NULL WHERE node_id=?""",
                    (now, node_id),
                )
                conn.execute(
                    "UPDATE federation_invitations SET revoked_at=? WHERE node_id=? AND used_at IS NULL",
                    (now, node_id),
                )
            elif action == "rotate":
                if (
                    row["revoked_at"]
                    or row["suspended"]
                    or not row["approved"]
                    or row["pending_hash"]
                ):
                    raise HTTPException(409, "Hospital is not eligible for rotation")
                replacement = secrets.token_urlsafe(32)
                key = _hash_token(replacement)
                bundle = json.dumps([replacement, secrets.token_urlsafe(32)])
                self.store.save(node_id, "pending-" + key, bundle)
                conn.execute(
                    "UPDATE federation_nodes SET pending_hash=? WHERE node_id=?",
                    (key, node_id),
                )
            else:
                raise HTTPException(404, "Unknown credential operation")
            self._log_event(conn, node_id, "credential_" + action, actor)
        if action == "revoke":
            if row["token_sha256"]:
                self.store.delete(
                    node_id, "callback-" + (row["callback_hash"] or row["token_sha256"])
                )
            if row["pending_hash"]:
                self.store.delete(node_id, "pending-" + row["pending_hash"])
        return self.get_node(node_id)

    def credential_info(self, node_id):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT callback_hash,token_sha256,revoked_at FROM federation_nodes WHERE node_id=?",
                (node_id,),
            ).fetchone()
        return (
            (row["callback_hash"] or row["token_sha256"])
            if row and not row["revoked_at"]
            else None
        )

    def record_heartbeat(
        self, node_id: str, body: NodeHeartbeatInput, *, token: Optional[str]
    ) -> dict[str, Any]:
        if not token:
            raise HTTPException(401, "Missing node credential")
        offer = None
        retired = None
        now_iso = _utc_now().isoformat()
        allowed_states = {"ONLINE", "IDLE", "BUSY", "DEGRADED", "ERROR"}
        state = (
            body.status.upper() if body.status.upper() in allowed_states else "ONLINE"
        )
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail=f"Node '{node_id}' not found"
                )
            if row["revoked_at"]:
                raise HTTPException(401, "CREDENTIAL_REVOKED")
            pending = row["pending_hash"]
            supplied = _hash_token(token)
            if (
                not secrets.compare_digest(row["token_sha256"], supplied)
                and supplied != pending
            ):
                raise HTTPException(401, "Invalid node credential")
            if row["suspended"]:
                raise HTTPException(
                    status_code=403, detail=f"Node '{node_id}' is suspended"
                )
            if pending:
                bundle = self.store.load(node_id, "pending-" + pending)
                if not bundle:
                    raise HTTPException(503, "CREDENTIAL_RECOVERY_REQUIRED")
                new_token, callback = json.loads(bundle)
                if _hash_token(new_token) != pending:
                    raise HTTPException(503, "CREDENTIAL_INVALID")
                if supplied == pending:
                    self.store.save(
                        node_id, "callback-" + _hash_token(callback), callback
                    )
                    conn.execute(
                        """UPDATE federation_nodes SET token_sha256=?,callback_hash=?,
                        pending_hash=NULL,credential_version=credential_version+1,health_reachable=NULL
                        WHERE node_id=?""",
                        (pending, _hash_token(callback), node_id),
                    )
                    self._log_event(conn, node_id, "credential_activated", node_id)
                    retired = row["callback_hash"] or row["token_sha256"]
                else:
                    # Local single-account deployment. Only transmit a DPAPI envelope.
                    offer = (
                        self.store.path(node_id, "pending-" + pending)
                        .read_bytes()
                        .hex()
                    )
            conn.execute(
                """
                UPDATE federation_nodes
                SET last_heartbeat_at = ?, last_state = ?, current_model_id = ?,
                    resources_json = ?, last_error = ?
                WHERE node_id = ?
                """,
                (
                    now_iso,
                    state,
                    body.current_model_id,
                    json.dumps(body.resources.model_dump()),
                    body.last_error,
                    node_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        if retired:
            self.store.delete(node_id, "pending-" + pending)
            self.store.delete(node_id, "callback-" + retired)
        result = self._row_to_public(updated)
        if offer:
            result["rotation_offer"] = {"version": pending, "protected": offer}
        return result

    def record_health_check(
        self,
        node_id: str,
        *,
        reachable: bool,
        latency_ms: float,
        error: Optional[str] = None,
    ) -> dict[str, Any]:
        now_iso = _utc_now().isoformat()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail=f"Node '{node_id}' not found"
                )
            conn.execute(
                """
                UPDATE federation_nodes
                SET credential_issue=?, last_callback_success=COALESCE(?,last_callback_success),
                    last_health_check_at = ?, health_reachable = ?, health_latency_ms = ?, last_error = ?
                WHERE node_id = ?
                """,
                (
                    (
                        error
                        if error and error.startswith("CREDENTIAL_")
                        else "AUTHENTICATION_FAILED"
                        if error == "HTTP 401"
                        else None
                    ),
                    now_iso if reachable else None,
                    now_iso,
                    1 if reachable else 0,
                    round(float(latency_ms), 2),
                    error,
                    node_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        return self._row_to_public(updated)

    def get_node(self, node_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM federation_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")
        return self._row_to_public(row)

    def list_nodes(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM federation_nodes ORDER BY registered_at ASC"
            ).fetchall()
        return [self._row_to_public(r) for r in rows]

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM federation_events ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "node_id": r["node_id"],
                "event_type": r["event_type"],
                "actor": r["actor"],
                "details": json.loads(r["details_json"]),
                "timestamp": r["timestamp"],
            }
            for r in rows
        ]

    def status_summary(self) -> dict[str, Any]:
        nodes = self.list_nodes()
        counts = {
            "revoked": sum(
                n["credential_status"] == "CREDENTIAL_REVOKED" for n in nodes
            ),
            "rotation_pending": sum(
                n["credential_status"] == "ROTATION_PENDING" for n in nodes
            ),
            "total_registered": len(nodes),
            "approved": sum(1 for n in nodes if n["approved"]),
            "pending_approval": sum(
                1 for n in nodes if n["connection_state"] == "PENDING_APPROVAL"
            ),
            "online": sum(
                1 for n in nodes if n["connection_state"] in ("ONLINE", "IDLE", "BUSY")
            ),
            "stale": sum(1 for n in nodes if n["connection_state"] == "STALE"),
            "offline": sum(1 for n in nodes if n["connection_state"] == "OFFLINE"),
            "suspended": sum(1 for n in nodes if n["connection_state"] == "SUSPENDED"),
        }
        return {
            "coordinator_state": "running",
            "mode": "local_independent_processes",
            "stale_threshold_s": self.stale_threshold_s,
            "offline_threshold_s": self.offline_threshold_s,
            "counts": counts,
            "nodes": nodes,
        }


@lru_cache(maxsize=4)
def _cached_registry(db_path: str) -> FederationNodeRegistry:
    return FederationNodeRegistry(db_path)


def get_federation_registry() -> FederationNodeRegistry:
    return _cached_registry(str(default_federation_db_path()))
