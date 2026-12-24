"""Phase 7.5 / 7.5.2: Controlled Model Activation and Autonomous Self-Healing Rollback."""
from __future__ import annotations

import hashlib
import io
import json
import math
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Request
from PIL import Image
from pydantic import BaseModel, Field

from src.auth import require_roles
from src.dataset_governance import DatasetGovernanceStore, get_governance_store
from src.model_registry import ModelRegistry, get_model_registry


def _make_smoke_png() -> bytes:
    """Deterministic valid 32x32 grayscale PNG used for pre-activation / recovery smoke tests."""
    arr = np.full((32, 32), 128, dtype=np.uint8)
    arr[8:24, 8:24] = 192
    buf = io.BytesIO()
    Image.fromarray(arr, mode="L").save(buf, format="PNG")
    return buf.getvalue()


_SMOKE_PNG = _make_smoke_png()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class ActivationRequestInput(BaseModel):
    version_id: str = Field(..., min_length=4, max_length=128)
    reason: str = Field(default="Controlled administrator activation", max_length=500)


class RollbackRequestInput(BaseModel):
    target_version_id: str = Field(..., min_length=4, max_length=128)
    reason: str = Field(..., min_length=3, max_length=500)


class ModelActivationManager:
    def __init__(
        self,
        governance: DatasetGovernanceStore,
        registry: ModelRegistry,
        active_engine: Optional[Any] = None,
        *,
        allow_fixture_bundles: bool = False,
    ):
        self.governance = governance
        self.registry = registry
        self.active_engine = active_engine
        self.allow_fixture_bundles = bool(allow_fixture_bundles)
        self.db_path = governance.db_path
        self._lock = threading.Lock()
        self._init_schema()
        if self.active_engine is not None:
            setter = getattr(self.active_engine, "set_failure_handler", None)
            if callable(setter):
                setter(self._on_runtime_failure)

    def _on_runtime_failure(
        self,
        disease: str,
        failed_model_id: str,
        reason: str,
        failed_generation: Optional[int] = None,
    ) -> dict[str, Any]:
        return self.handle_technical_failure(
            disease,
            reason,
            failed_model_id=failed_model_id,
            failed_generation=failed_generation,
            actor={"username": "self-healing-monitor", "role": "system"},
        )

    def attach_engine(self, engine: Any, *, restore_persisted: bool = True) -> dict[str, Any]:
        with self._lock:
            self.active_engine = engine
            setter = getattr(engine, "set_failure_handler", None)
            if callable(setter):
                setter(self._on_runtime_failure)
        if restore_persisted:
            return self.restore_on_startup()
        return {"restored": False, "diseases": {}}

    def _load_and_verify_bundle(self, rec: dict[str, Any]) -> tuple[Any, float]:
        """Strictly load and smoke-test a real executable ResearchImageModel bundle.

        Raises ValueError if manifest, weights, hash, canonical model_id, preprocessing, or smoke test fails.
        """
        t0 = time.perf_counter()
        bundle_dir = Path(rec["artifact_dir"])
        if not bundle_dir.exists() or not bundle_dir.is_dir():
            raise ValueError(f"Model bundle directory missing: {bundle_dir}")
        manifest_path = bundle_dir / "manifest.json"
        if not manifest_path.exists():
            raise ValueError(f"Missing manifest.json in model bundle: {bundle_dir}")
        weights_path = bundle_dir / "weights.pt"
        if not weights_path.exists():
            raise ValueError(f"Missing weights.pt in model bundle: {bundle_dir}")
        actual_sha = _sha256_file(weights_path)
        if actual_sha != rec["weights_sha256"]:
            raise ValueError("Model weights SHA-256 mismatch against registry record")

        from src.image_model import ResearchImageModel

        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        is_fixture = bool(manifest_data.get("fixture_only", False))
        loaded = ResearchImageModel.load(bundle_dir, allow_fixture=self.allow_fixture_bundles and is_fixture)

        if loaded.disease != rec["disease"]:
            raise ValueError(f"Bundle disease {loaded.disease} does not match registry disease {rec['disease']}")
        if loaded.model_id != rec["model_id"]:
            raise ValueError(
                f"Canonical model_id mismatch: loaded bundle {loaded.model_id} != registry {rec['model_id']}"
            )

        score = float(loaded.predict(_SMOKE_PNG))
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError(f"Smoke test returned invalid score: {score}")

        return loaded, (time.perf_counter() - t0) * 1000.0

    def _swap_runtime_if_attached(
        self,
        rec: Optional[dict[str, Any]],
        *,
        reason: Optional[str] = None,
        generation: Optional[int] = None,
    ) -> tuple[Any, float]:
        if self.active_engine is None:
            return None, 0.0
        if rec is None:
            self.active_engine.swap_model(None, reason=reason or "No verified active model available", generation=generation)
            return None, 0.0
        loaded, load_ms = self._load_and_verify_bundle(rec)
        self.active_engine.swap_model(loaded, reason=None, generation=generation)
        return loaded, load_ms

    def restore_on_startup(self) -> dict[str, Any]:
        """Restore persisted active model(s), or reconcile a freshly configured baseline."""
        results: dict[str, Any] = {}
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM model_activation_state").fetchall()
        seen_diseases: set[str] = set()
        for row in rows:
            disease = row["disease"]
            seen_diseases.add(disease)
            vid = row["active_version_id"]
            if row["status"] == "unavailable":
                # Do not silently reactivate an environment-configured model after an unavailable state.
                self._swap_runtime_if_attached(None, reason=f"Persisted {disease} model state is unavailable")
                results[disease] = {"restored": False, "status": "unavailable"}
                continue
            if row["status"] != "active" or not vid:
                continue
            try:
                rec = self.registry.get_version(vid)
                if rec["status"] != "approved":
                    raise ValueError(f"Persisted active model is no longer approved (registry status: {rec['status']})")
                gen = int(row["activation_generation"]) if "activation_generation" in row.keys() and row["activation_generation"] is not None else 1
                loaded, load_ms = self._swap_runtime_if_attached(rec, generation=gen)
                results[disease] = {
                    "restored": True,
                    "version_id": vid,
                    "model_id": loaded.model_id if loaded else rec["model_id"],
                    "load_ms": round(load_ms, 3),
                }
            except Exception as exc:
                recovery = self.handle_technical_failure(
                    disease,
                    f"Startup restoration failed for {row['active_model_id']}: {exc}",
                    failed_model_id=row["active_model_id"],
                )
                results[disease] = {
                    "restored": False,
                    "error": str(exc),
                    "recovery": recovery,
                }

        # Reconcile an explicitly configured baseline on a fresh installation (no activation row yet).
        if self.active_engine is not None:
            snap_fn = getattr(self.active_engine, "get_model_snapshot", None)
            loaded_model = snap_fn()[0] if callable(snap_fn) else getattr(self.active_engine, "_model", None)
            bundle_dir = getattr(loaded_model, "bundle_dir", None) if loaded_model is not None else None
            if loaded_model is not None and loaded_model.disease not in seen_diseases and bundle_dir is not None:
                disease = loaded_model.disease
                is_fixture = bool(loaded_model.manifest.get("fixture_only", False))
                if is_fixture and not self.allow_fixture_bundles:
                    self._swap_runtime_if_attached(None, reason="Fixture bundle cannot be baseline-activated in production")
                    results[disease] = {"restored": False, "error": "Fixture bundle rejected"}
                else:
                    try:
                        rec = self.registry.import_baseline(bundle_dir)
                        if rec["status"] != "approved":
                            self._swap_runtime_if_attached(
                                None, reason=f"Configured baseline is {rec['status']} in registry"
                            )
                            results[disease] = {"restored": False, "status": rec["status"]}
                        else:
                            now_iso = datetime.now(timezone.utc).isoformat()
                            with self.connect() as conn:
                                conn.execute(
                                    """
                                    INSERT INTO model_activation_state (
                                        disease, active_version_id, active_model_id,
                                        previous_version_id, previous_model_id,
                                        activated_at, activated_by, status, activation_generation
                                    ) VALUES (?, ?, ?, NULL, NULL, ?, ?, 'active', 1)
                                    """,
                                    (disease, rec["id"], rec["model_id"], now_iso, "system-startup"),
                                )
                                self._log_history(
                                    conn,
                                    disease=disease,
                                    action="baseline_reconcile",
                                    from_version_id=None,
                                    to_version_id=rec["id"],
                                    actor_username="system-startup",
                                    reason="Reconciled configured baseline on fresh startup",
                                    duration_ms=0.0,
                                    details={"bundle_dir": str(bundle_dir), "model_id": rec["model_id"]},
                                )
                            self.active_engine.swap_model(loaded_model, reason=None, generation=1)
                            results[disease] = {
                                "restored": True,
                                "baseline_imported": True,
                                "version_id": rec["id"],
                                "model_id": rec["model_id"],
                            }
                    except Exception as exc:
                        results[disease] = {"restored": False, "error": str(exc)}

        return {"restored": any(v.get("restored") for v in results.values()), "diseases": results}

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_activation_state (
                    disease TEXT PRIMARY KEY,
                    active_version_id TEXT,
                    active_model_id TEXT,
                    previous_version_id TEXT,
                    previous_model_id TEXT,
                    activated_at TEXT,
                    activated_by TEXT,
                    status TEXT NOT NULL,
                    activation_generation INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(model_activation_state)").fetchall()}
            if "activation_generation" not in cols:
                conn.execute("ALTER TABLE model_activation_state ADD COLUMN activation_generation INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_activation_history (
                    id TEXT PRIMARY KEY,
                    disease TEXT NOT NULL,
                    action TEXT NOT NULL,
                    from_version_id TEXT,
                    to_version_id TEXT,
                    actor_username TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    duration_ms REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    details_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_incidents (
                    id TEXT PRIMARY KEY,
                    disease TEXT NOT NULL,
                    model_version_id TEXT,
                    incident_type TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    recovered INTEGER NOT NULL,
                    restored_version_id TEXT,
                    timestamp TEXT NOT NULL
                )
                """
            )

    def _log_history(
        self,
        conn: sqlite3.Connection,
        *,
        disease: str,
        action: str,
        from_version_id: Optional[str],
        to_version_id: Optional[str],
        actor_username: str,
        reason: str,
        duration_ms: float,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO model_activation_history (
                id, disease, action, from_version_id, to_version_id,
                actor_username, reason, duration_ms, timestamp, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                disease,
                action,
                from_version_id,
                to_version_id,
                actor_username,
                reason,
                round(duration_ms, 3),
                datetime.now(timezone.utc).isoformat(),
                json.dumps(details or {}),
            ),
        )

    def preflight(self, version_id: str, *, actor: dict[str, Any], verify_load: bool = True) -> dict[str, Any]:
        rec = self.registry.get_version(version_id)
        reasons: list[str] = []
        if rec["status"] != "approved":
            reasons.append(f"Registry status is {rec['status']} (must be approved)")
        ver = self.registry.verify_integrity(version_id, actor=actor)
        if not ver["valid"]:
            reasons.append(f"Artifact integrity failed: {ver['reason']}")
        if rec.get("snapshot_id"):
            try:
                snap_ver = self.governance.verify_snapshot(rec["snapshot_id"])
                if not snap_ver.get("valid"):
                    reasons.append(f"Snapshot {rec['snapshot_id']} failed verification")
            except Exception as exc:
                reasons.append(f"Snapshot verification error: {exc}")
        if verify_load and self.active_engine is not None and not reasons:
            try:
                self._load_and_verify_bundle(rec)
            except Exception as exc:
                reasons.append(f"Bundle load / smoke test failed: {exc}")
        return {
            "version_id": version_id,
            "model_id": rec["model_id"],
            "disease": rec["disease"],
            "eligible": len(reasons) == 0,
            "blocking_reasons": reasons,
        }

    def activate(self, body: ActivationRequestInput, *, actor: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not self._lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another activation or rollback is already in progress")
        try:
            pf = self.preflight(body.version_id, actor=actor, verify_load=False)
            if not pf["eligible"]:
                raise HTTPException(status_code=400, detail="; ".join(pf["blocking_reasons"]))
            rec = self.registry.get_version(body.version_id)
            disease = rec["disease"]
            now_iso = datetime.now(timezone.utc).isoformat()
            with self.connect() as conn:
                cur = conn.execute("SELECT * FROM model_activation_state WHERE disease = ?", (disease,)).fetchone()
                prev_vid = cur["active_version_id"] if cur else None
                prev_mid = cur["active_model_id"] if cur else None
                prev_gen = int(cur["activation_generation"]) if (cur and cur["activation_generation"] is not None) else 0
            next_gen = prev_gen + 1

            # Load and smoke-test candidate BEFORE mutating runtime or DB state.
            previous_runtime_model = None
            load_ms = 0.0
            if self.active_engine is not None:
                try:
                    loaded, load_ms = self._load_and_verify_bundle(rec)
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"Runtime bundle verification failed: {exc}") from exc
                previous_runtime_model = self.active_engine.swap_model(loaded, reason=None, generation=next_gen)

            try:
                with self.connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO model_activation_state (
                            disease, active_version_id, active_model_id,
                            previous_version_id, previous_model_id,
                            activated_at, activated_by, status, activation_generation
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(disease) DO UPDATE SET
                            previous_version_id = excluded.previous_version_id,
                            previous_model_id = excluded.previous_model_id,
                            active_version_id = excluded.active_version_id,
                            active_model_id = excluded.active_model_id,
                            activated_at = excluded.activated_at,
                            activated_by = excluded.activated_by,
                            status = excluded.status,
                            activation_generation = excluded.activation_generation
                        """,
                        (disease, rec["id"], rec["model_id"], prev_vid, prev_mid, now_iso, actor["username"], "active", next_gen),
                    )
                    duration_ms = (time.perf_counter() - t0) * 1000.0
                    self._log_history(
                        conn,
                        disease=disease,
                        action="activate",
                        from_version_id=prev_vid,
                        to_version_id=rec["id"],
                        actor_username=actor["username"],
                        reason=body.reason,
                        duration_ms=duration_ms,
                        details={"load_ms": round(load_ms, 3), "activation_generation": next_gen},
                    )
            except Exception as exc:
                # Roll back runtime model if DB persistence fails so runtime & DB never diverge.
                if self.active_engine is not None:
                    self.active_engine.swap_model(previous_runtime_model, reason=None, generation=prev_gen)
                raise HTTPException(status_code=500, detail=f"Activation persistence failed: {exc}") from exc

            st = self.status(disease=disease)
            if self.active_engine is not None and not st["identity_consistent"]:
                raise HTTPException(status_code=500, detail="Post-activation identity consistency check failed")
            return st
        finally:
            self._lock.release()

    def rollback(self, body: RollbackRequestInput, *, actor: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not self._lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another activation or rollback is already in progress")
        try:
            pf = self.preflight(body.target_version_id, actor=actor, verify_load=False)
            if not pf["eligible"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"Target not eligible for rollback: {'; '.join(pf['blocking_reasons'])}",
                )
            target = self.registry.get_version(body.target_version_id)
            disease = target["disease"]
            now_iso = datetime.now(timezone.utc).isoformat()
            with self.connect() as conn:
                cur = conn.execute("SELECT * FROM model_activation_state WHERE disease = ?", (disease,)).fetchone()
                prev_vid = cur["active_version_id"] if cur else None
                prev_mid = cur["active_model_id"] if cur else None
                prev_gen = int(cur["activation_generation"]) if (cur and cur["activation_generation"] is not None) else 0
            next_gen = prev_gen + 1

            previous_runtime_model = None
            load_ms = 0.0
            if self.active_engine is not None:
                try:
                    loaded, load_ms = self._load_and_verify_bundle(target)
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"Rollback bundle verification failed: {exc}") from exc
                previous_runtime_model = self.active_engine.swap_model(loaded, reason=None, generation=next_gen)

            try:
                with self.connect() as conn:
                    conn.execute(
                        """
                        UPDATE model_activation_state
                        SET active_version_id = ?, active_model_id = ?,
                            previous_version_id = ?, previous_model_id = ?,
                            activated_at = ?, activated_by = ?, status = ?,
                            activation_generation = ?
                        WHERE disease = ?
                        """,
                        (target["id"], target["model_id"], prev_vid, prev_mid, now_iso, actor["username"], "active", next_gen, disease),
                    )
                    duration_ms = (time.perf_counter() - t0) * 1000.0
                    self._log_history(
                        conn,
                        disease=disease,
                        action="rollback",
                        from_version_id=prev_vid,
                        to_version_id=target["id"],
                        actor_username=actor["username"],
                        reason=body.reason,
                        duration_ms=duration_ms,
                        details={"load_ms": round(load_ms, 3), "activation_generation": next_gen},
                    )
            except Exception as exc:
                if self.active_engine is not None:
                    self.active_engine.swap_model(previous_runtime_model, reason=None, generation=prev_gen)
                raise HTTPException(status_code=500, detail=f"Rollback persistence failed: {exc}") from exc

            return self.status(disease=disease)
        finally:
            self._lock.release()

    def handle_technical_failure(
        self,
        disease: str,
        reason: str,
        *,
        failed_model_id: Optional[str] = None,
        failed_generation: Optional[int] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        sys_actor = actor or {"username": "self-healing-monitor", "role": "system"}
        with self._lock:
            with self.connect() as conn:
                cur = conn.execute("SELECT * FROM model_activation_state WHERE disease = ?", (disease,)).fetchone()
                active_vid = cur["active_version_id"] if cur else None
                active_mid = cur["active_model_id"] if cur else None
                active_gen = int(cur["activation_generation"]) if (cur and cur["activation_generation"] is not None) else 0
                recovery_vid = cur["previous_version_id"] if cur else None

            # Ignore stale failure notifications belonging to a replaced model or older activation generation.
            if (failed_model_id and active_mid and failed_model_id != active_mid) or (
                failed_generation is not None and active_gen and failed_generation != active_gen
            ):
                return {
                    "disease": disease,
                    "ignored_stale_failure": True,
                    "failed_model_id": failed_model_id,
                    "failed_generation": failed_generation,
                    "active_model_id": active_mid,
                    "active_generation": active_gen,
                    "recovered": False,
                    "restored_version_id": None,
                    "restored_model_id": None,
                    "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                }

            failed_vid = active_vid
            recovered = False
            restored_vid = None
            restored_mid = None
            next_gen = active_gen + 1

            if failed_vid:
                with self.registry.connect() as rconn:
                    cur_reg = rconn.execute("SELECT status FROM model_registry_versions WHERE id = ?", (failed_vid,)).fetchone()
                    if cur_reg and cur_reg["status"] not in ("archived", "rejected"):
                        rconn.execute(
                            "UPDATE model_registry_versions SET status = ? WHERE id = ?",
                            ("integrity_failed", failed_vid),
                        )
                    self.registry._log_event(
                        rconn,
                        failed_vid,
                        "quarantined",
                        sys_actor,
                        notes=reason,
                        details={"failed_model_id": failed_model_id or active_mid, "failed_generation": active_gen},
                    )

            if recovery_vid and recovery_vid != failed_vid:
                try:
                    ver = self.registry.verify_integrity(recovery_vid, actor=sys_actor)
                    if ver["valid"]:
                        target = self.registry.get_version(recovery_vid)
                        if target["status"] == "approved":
                            self._swap_runtime_if_attached(target, generation=next_gen)
                            with self.connect() as conn:
                                conn.execute(
                                    """
                                    UPDATE model_activation_state
                                    SET active_version_id = ?, active_model_id = ?,
                                        previous_version_id = NULL, previous_model_id = NULL,
                                        activated_at = ?, activated_by = ?, status = ?,
                                        activation_generation = ?
                                    WHERE disease = ?
                                    """,
                                    (
                                        target["id"],
                                        target["model_id"],
                                        datetime.now(timezone.utc).isoformat(),
                                        sys_actor["username"],
                                        "active",
                                        next_gen,
                                        disease,
                                    ),
                                )
                            recovered = True
                            restored_vid = recovery_vid
                            restored_mid = target["model_id"]
                except Exception:
                    recovered = False

            if not recovered:
                self._swap_runtime_if_attached(None, reason=f"Active model quarantined: {reason}", generation=next_gen)
                with self.connect() as conn:
                    conn.execute(
                        "UPDATE model_activation_state SET status = ?, activation_generation = ? WHERE disease = ?",
                        ("unavailable", next_gen, disease),
                    )

            duration_ms = (time.perf_counter() - t0) * 1000.0
            with self.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO model_incidents (
                        id, disease, model_version_id, incident_type, reason,
                        recovered, restored_version_id, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        disease,
                        failed_vid,
                        "technical_failure",
                        reason,
                        1 if recovered else 0,
                        restored_vid,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                self._log_history(
                    conn,
                    disease=disease,
                    action="auto_rollback" if recovered else "quarantine",
                    from_version_id=failed_vid,
                    to_version_id=restored_vid,
                    actor_username=sys_actor["username"],
                    reason=reason,
                    duration_ms=duration_ms,
                    details={
                        "failed_model_id": failed_model_id or active_mid,
                        "restored_model_id": restored_mid,
                    },
                )
            return {
                "disease": disease,
                "failed_version_id": failed_vid,
                "failed_model_id": failed_model_id or active_mid,
                "recovered": recovered,
                "restored_version_id": restored_vid,
                "restored_model_id": restored_mid,
                "duration_ms": round(duration_ms, 3),
                "status": self.status(disease=disease),
            }

    def status(self, disease: str = "pneumonia") -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM model_activation_state WHERE disease = ?", (disease,)).fetchone()
        base = (
            dict(row)
            if row
            else {
                "disease": disease,
                "status": "not_configured",
                "active_version_id": None,
                "active_model_id": None,
                "previous_version_id": None,
                "previous_model_id": None,
                "activated_at": None,
                "activated_by": None,
            }
        )
        rt_status = self.active_engine.status() if self.active_engine is not None else None
        rt_model_id = rt_status.get("model_id") if rt_status else None
        rt_available = bool(rt_status.get("available")) if rt_status else False
        ev_status = self.registry.evaluator.status() if getattr(self.registry, "evaluator", None) is not None else None
        ev_model_id = ev_status.get("model_id") if ev_status else None
        ev_available = bool(ev_status.get("available")) if ev_status else False
        consistent = (
            True
            if (base["active_model_id"] is None and rt_model_id is None)
            else (base["active_model_id"] == rt_model_id)
        )
        same_eval_engine = (
            (self.active_engine is self.registry.evaluator.active_engine)
            if (self.active_engine is not None and getattr(self.registry, "evaluator", None) is not None)
            else None
        )
        base.update(
            {
                "runtime_model_id": rt_model_id,
                "runtime_available": rt_available,
                "evaluation_model_id": ev_model_id,
                "evaluation_available": ev_available,
                "runtime_evaluation_consistent": (rt_model_id == ev_model_id and rt_available == ev_available) if ev_status is not None else None,
                "same_inference_and_eval_engine": same_eval_engine,
                "identity_consistent": consistent,
            }
        )
        return base

    def eligible(self) -> dict[str, Any]:
        return self.registry.list_versions(status="approved")

    def history(self, limit: int = 50) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM model_activation_history ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        items = [dict(r) for r in rows]
        return {"items": items, "total": len(items)}

    def incidents(self, limit: int = 50) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM model_incidents ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        items = [dict(r) for r in rows]
        return {"items": items, "total": len(items)}

    def health(self, disease: str = "pneumonia") -> dict[str, Any]:
        st = self.status(disease=disease)
        inc = self.incidents(limit=10)
        hist = self.history(limit=20)["items"]
        last_recovery = next((h for h in hist if h["action"] in ("auto_rollback", "rollback")), None)
        return {
            "disease": disease,
            "activation_status": st["status"],
            "active_model_id": st.get("active_model_id"),
            "runtime_model_id": st.get("runtime_model_id"),
            "runtime_available": st.get("runtime_available"),
            "evaluation_model_id": st.get("evaluation_model_id"),
            "evaluation_available": st.get("evaluation_available"),
            "runtime_evaluation_consistent": st.get("runtime_evaluation_consistent"),
            "same_inference_and_eval_engine": st.get("same_inference_and_eval_engine"),
            "identity_consistent": st.get("identity_consistent"),
            "recovery_ready": st.get("previous_version_id") is not None,
            "previous_model_id": st.get("previous_model_id"),
            "incident_count": inc["total"],
            "last_recovery_duration_ms": last_recovery["duration_ms"] if last_recovery else None,
            "last_recovery_action": last_recovery["action"] if last_recovery else None,
        }


@lru_cache(maxsize=4)
def _cached_activation_manager(db_path: str) -> ModelActivationManager:
    return ModelActivationManager(get_governance_store(), get_model_registry())


def get_activation_manager() -> ModelActivationManager:
    return _cached_activation_manager(str(get_governance_store().db_path))


def create_activation_router(manager: Optional[ModelActivationManager] = None) -> APIRouter:
    api = APIRouter(prefix="/api/activation", tags=["Controlled model activation and rollback"])

    def mgr() -> ModelActivationManager:
        return manager if manager is not None else get_activation_manager()

    def _actor(request: Request, *roles: str) -> dict[str, Any]:
        principal = require_roles(request, *roles)
        return {key: principal[key] for key in ("id", "username", "role", "authenticated")}

    @api.get("/status")
    def get_status(request: Request, disease: str = "pneumonia"):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().status(disease=disease)

    @api.get("/eligible")
    def get_eligible(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().eligible()

    @api.get("/history")
    def get_history(request: Request, limit: int = Query(50, ge=1, le=200)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().history(limit=limit)

    @api.get("/recovery-models")
    def get_recovery(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().eligible()

    @api.post("/preflight")
    def post_preflight(body: ActivationRequestInput, request: Request):
        actor = _actor(request, "admin", "reviewer", "researcher")
        return mgr().preflight(body.version_id, actor=actor)

    @api.post("/activate")
    def post_activate(body: ActivationRequestInput, request: Request):
        actor = _actor(request, "admin")
        return mgr().activate(body, actor=actor)

    @api.post("/rollback")
    def post_rollback(body: RollbackRequestInput, request: Request):
        actor = _actor(request, "admin")
        return mgr().rollback(body, actor=actor)

    @api.post("/verify")
    def post_verify(request: Request, disease: str = "pneumonia"):
        require_roles(request, "admin", "reviewer", "researcher")
        return mgr().health(disease=disease)

    @api.get("/incidents")
    def get_incidents(request: Request, limit: int = Query(50, ge=1, le=200)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().incidents(limit=limit)

    @api.get("/health")
    def get_health(request: Request, disease: str = "pneumonia"):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return mgr().health(disease=disease)

    return api


router = create_activation_router()
