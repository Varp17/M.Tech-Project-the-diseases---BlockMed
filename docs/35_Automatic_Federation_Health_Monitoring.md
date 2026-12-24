# 35. Automatic Federation Health Monitoring (Phase 8.1.3B.1)

## Architecture
- **`src/federation/health_monitor.py` (`FederationHealthMonitor`)**:
  - Background daemon thread managed by FastAPI `lifespan` in `src/server.py` (`start()` on startup, `stop()` on shutdown).
  - Dynamically discovers approved, non-suspended nodes from `FederationNodeRegistry`.
  - Calls **`query_node_health()`** (`src/federation/node_client.py`) using bounded concurrent `ThreadPoolExecutor` requests with per-request timeout (`3.0s` default) and strict loopback host enforcement.
  - Persists results via **`registry.record_health_check()`** (`src/federation/node_registry.py`), recording `last_health_check_at`, `health_reachable`, `health_latency_ms`, and `last_error`.
  - Callback tokens are stored **in-memory only** (`_callback_tokens`) when nodes enroll through `POST /api/federation/nodes/register` — never stored in plaintext in SQLite, command-line arguments, logs, or API responses.

## State Precedence
- `PENDING_APPROVAL`: not yet approved by admin.
- `SUSPENDED`: administratively suspended.
- `OFFLINE` / `STALE`: heartbeat age exceeds offline/stale thresholds.
- `DEGRADED`: heartbeat is fresh but HTTP callback failed (`health_reachable == 0`).
- `ONLINE`: approved, not suspended, fresh heartbeat, and reachable HTTP listener.

## Launcher Update
- `START_FEDERATION.bat` now invokes `"%PY%" -m src.federation.supervisor start` and displays node status instead of spawning unmanaged processes directly.
