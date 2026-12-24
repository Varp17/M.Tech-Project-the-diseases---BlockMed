"""Phase 8.1.3B.1 / 8.1.3B.2: Automatic bidirectional coordinator-to-node health monitor.

Callback tokens are persisted in a coordinator-local file directory outside
SQLite so they survive coordinator restarts without storing plaintext secrets
in SQLite tables, audit logs, process arguments, or API responses.
"""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from src.federation.credential_store import (
    CredentialError,
    FederationCredentialStore,
    digest,
)
from src.federation.node_client import query_node_health
from src.federation.node_registry import FederationNodeRegistry, get_federation_registry

_SAFE_ID = re.compile(r"^[a-zA-Z0-9._-]+$")


class FederationHealthMonitor:
    """Background worker that polls approved research nodes via query_node_health()
    and persists reachability/latency through registry.record_health_check()."""

    def __init__(
        self,
        registry: FederationNodeRegistry,
        *,
        poll_interval_s: float = 10.0,
        request_timeout_s: float = 3.0,
        max_workers: int = 4,
        tokens_dir: Optional[Path | str] = None,
    ):
        self.registry = registry
        self.poll_interval_s = float(poll_interval_s)
        self.request_timeout_s = float(request_timeout_s)
        self.max_workers = max(1, max_workers)
        self.tokens_dir = (
            Path(tokens_dir).resolve()
            if tokens_dir is not None
            else (self.registry.db_path.parent / "callback_tokens").resolve()
        )
        self.tokens_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._callback_tokens: dict[str, str] = {}
        self._consecutive_failures: dict[str, int] = {}
        self._total_cycles = 0
        self._last_cycle_at: Optional[str] = None
        self._last_successful_cycle_at: Optional[str] = None
        self._last_summary: dict[str, Any] = {}
        self._load_persisted_tokens()

    def _load_persisted_tokens(self):
        self._callback_tokens.clear()
        self._issues = {}
        self._pending_migration = 0
        self._restored_at = datetime.now(timezone.utc).isoformat()
        store = FederationCredentialStore(self.tokens_dir)
        for node in self.registry.list_nodes():
            nid = node["node_id"]
            key = self.registry.credential_info(nid)
            if not key:
                continue
            try:
                purpose = "callback-" + key
                old = self.tokens_dir / (nid + ".json")
                if (
                    old.is_file()
                    and _SAFE_ID.fullmatch(nid)
                    and not store.path(nid, purpose).exists()
                ):
                    self._pending_migration += 1
                    store.migrate(nid, purpose, old, lambda v: digest(v) == key)
                    self._pending_migration -= 1
                value = store.load(nid, purpose)
                if not value:
                    self._issues[nid] = "CREDENTIAL_MISSING"
                elif digest(value) != key:
                    self._issues[nid] = "CREDENTIAL_INVALID"
                else:
                    self._callback_tokens[nid] = value
            except CredentialError as exc:
                self._issues[nid] = str(exc)

    def register_callback_token(self, node_id: str, token: str) -> None:
        with self._lock:
            if digest(token) != self.registry.credential_info(node_id):
                raise CredentialError("CREDENTIAL_INVALID")
            FederationCredentialStore(self.tokens_dir).save(
                node_id, "callback-" + digest(token), token
            )
            self._callback_tokens[node_id] = token

    def revoke_callback_token(self, node_id: str) -> None:
        with self._lock:
            token = self._callback_tokens.pop(node_id, None)
            if token:
                FederationCredentialStore(self.tokens_dir).delete(
                    node_id, "callback-" + digest(token)
                )

    def refresh(self):
        with self._lock:
            self._load_persisted_tokens()

    def start(self) -> None:
        with self._lock:
            self._load_persisted_tokens()
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                daemon=True,
                name="blockmed-federation-health-monitor",
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:
                with self._lock:
                    self._last_summary = {"cycle_error": type(exc).__name__}
            self._stop_event.wait(timeout=self.poll_interval_s)

    def _check_one(self, node: dict[str, Any], token: Optional[str]) -> dict[str, Any]:
        node_id = node["node_id"]
        if not token:
            res: dict[str, Any] = {
                "reachable": False,
                "latency_ms": 0.0,
                "error": self._issues.get(node_id, "CREDENTIAL_MISSING"),
            }
        else:
            res = query_node_health(
                expected_node_id=node_id,
                host=node["host"],
                port=int(node["port"]),
                node_token=token,
                timeout_s=self.request_timeout_s,
            )
        self.registry.record_health_check(
            node_id,
            reachable=bool(res.get("reachable")),
            latency_ms=float(res.get("latency_ms", 0.0)),
            error=str(res.get("error")) if res.get("error") is not None else None,
        )
        return {"node_id": node_id, **res}

    def run_once(self) -> dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        nodes = [
            n
            for n in self.registry.list_nodes()
            if n["approved"]
            and not n["suspended"]
            and n["credential_status"] != "CREDENTIAL_REVOKED"
        ]
        with self._lock:
            self._load_persisted_tokens()
            tokens_snapshot = dict(self._callback_tokens)

        results: list[dict[str, Any]] = []
        if nodes:
            with ThreadPoolExecutor(
                max_workers=min(self.max_workers, len(nodes))
            ) as pool:
                futures = [
                    pool.submit(self._check_one, n, tokens_snapshot.get(n["node_id"]))
                    for n in nodes
                ]
                for fut in as_completed(futures):
                    results.append(fut.result())

        latencies = [float(r["latency_ms"]) for r in results if r.get("reachable")]
        healthy = sum(1 for r in results if r.get("reachable"))
        auth_failures = sum(1 for r in results if r.get("status_code") == 401)

        with self._lock:
            self._total_cycles += 1
            self._last_cycle_at = now_iso
            if results and healthy == len(results):
                self._last_successful_cycle_at = now_iso
            for r in results:
                nid = r["node_id"]
                if r.get("reachable"):
                    self._consecutive_failures[nid] = 0
                else:
                    self._consecutive_failures[nid] = (
                        self._consecutive_failures.get(nid, 0) + 1
                    )
            self._last_summary = {
                "monitored_nodes": len(nodes),
                "healthy_nodes": healthy,
                "degraded_or_unreachable": len(nodes) - healthy,
                "auth_failures": auth_failures,
                "avg_latency_ms": round(sum(latencies) / len(latencies), 2)
                if latencies
                else None,
                "checked_at": now_iso,
            }
            return dict(self._last_summary)

    def status(self) -> dict[str, Any]:
        with self._lock:
            running = self._thread is not None and self._thread.is_alive()
            return {
                "monitoring_enabled": True,
                "worker_running": running,
                "poll_interval_s": self.poll_interval_s,
                "request_timeout_s": self.request_timeout_s,
                "total_cycles": self._total_cycles,
                "last_cycle_at": self._last_cycle_at,
                "last_successful_cycle_at": self._last_successful_cycle_at,
                "credential_migrations_pending": self._pending_migration,
                "credentials_missing": list(self._issues.values()).count(
                    "CREDENTIAL_MISSING"
                ),
                "credential_recovery_failures": len(self._issues),
                "credential_issues": dict(self._issues),
                "credential_recovery_at": self._restored_at,
                "callback_tokens_loaded": len(self._callback_tokens),
                **self._last_summary,
            }


@lru_cache(maxsize=4)
def _cached_monitor(db_path: str) -> FederationHealthMonitor:
    return FederationHealthMonitor(get_federation_registry())


def get_federation_health_monitor() -> FederationHealthMonitor:
    return _cached_monitor(str(get_federation_registry().db_path))
