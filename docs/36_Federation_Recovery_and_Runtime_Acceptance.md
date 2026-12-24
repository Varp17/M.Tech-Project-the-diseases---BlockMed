# 36. Federation Recovery and Runtime Acceptance (Phase 8.1.3B.2)

## Root Cause of Coordinator Restart Failure
`FederationHealthMonitor._callback_tokens` was stored solely in memory (`dict[str, str]`). On coordinator restart, the dictionary was empty, so enrolled hospitals sending valid heartbeats failed outbound `/node/health` callbacks with `"No callback token registered in coordinator session"` and transitioned to `DEGRADED`.

## Implemented Solution
- **Protected Callback Token Persistence (`src/federation/health_monitor.py`)**:
  - Callback tokens are now stored atomically in `<coordinator_db_dir>/callback_tokens/<node_id>.json`, **outside SQLite** (zero plaintext secrets in SQLite tables, audit logs, process arguments, or API responses).
  - On `__init__()` and `start()`, `_load_persisted_tokens()` automatically reloads tokens only for currently registered nodes.
  - `revoke_callback_token()` removes both the in-memory entry and the persisted file.
- **Health Freshness & `VERIFYING` State (`src/federation/node_registry.py`)**:
  - Approved nodes with a fresh heartbeat but no verified HTTP callback yet report `VERIFYING` instead of `ONLINE`.
  - Expired callback evidence (`last_health_check_at` older than `offline_threshold_s`) transitions to `STALE`.
- **Live Acceptance Script (`scripts/verify_federation_runtime.py`)**:
  - Runs the actual `src.server:app` with `BLOCKMED_AUTH_MODE=required`, isolated temporary databases, admin login + CSRF, 3 node-bound invitations, 3 real loopback HTTP listeners, bidirectional health checks, and a fresh `FederationHealthMonitor` restart recovery check, saving `artifacts/verification/federation_runtime_results.json`.
