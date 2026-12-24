# 38 — Four-Process Runtime Verification (Phase 8.1.3B.4)

**Date:** 2026-12-22
**Script:** `scripts/verify_four_process_runtime.py`
**Evidence:**
- `artifacts/verification/four_process_runtime_results.json`
- `artifacts/verification/four_process_runtime_metrics.csv`

## Scope

Verified a real four-process distributed runtime on Windows using isolated temporary storage and ephemeral loopback ports (no synthetic in-process `TestClient` coordinator):

- **1 real coordinator OS process:** `uvicorn src.server:app` with `BLOCKMED_AUTH_MODE=required` on port `64280`.
- **3 real hospital OS processes:** `src.federation.node` (`site-a`, `site-b`, `site-c`) with DPAPI-protected enrollment credentials (no tokens passed on CLI args).

## Observed Results

| Scenario | Duration (s) | Result |
|---|---:|---|
| Coordinator startup | 5.201 | PASS |
| Enroll & approve 3 hospital nodes | 3.828 | PASS |
| Initial 3/3 nodes ONLINE | 5.100 | PASS |
| Duplicate start protection (`site-a`) | 0.000 | PASS |
| Graceful stop (`site-b` via `database/shutdown.request`) | 2.021 | PASS |
| Restart (`site-b` back ONLINE) | 1.237 | PASS |
| Coordinator OS-process terminate & restart recovery (3/3 ONLINE) | 3.884 | PASS |
| Graceful shutdown & all ports released | 0.000 | PASS |

### Process IDs & Ports

| Node | PID (initial) | Port |
|---|---:|---:|
| Coordinator | (ephemeral uvicorn) | 64280 |
| `site-a` | 26244 | 64281 |
| `site-b` | 31248 | 64282 |
| `site-c` | 31888 | 64283 |

## Regression Tests

- `.\.venv\Scripts\python.exe -m pytest tests/test_federation_nodes.py tests/test_federation_health_monitor.py tests/test_federation_credentials.py -q` → **13 passed in 14.71s**.

## Implementation Changes

- `src/federation/node.py`: Added `database/shutdown.request` polling (checking `launch_id`) inside the heartbeat wait loop for graceful Windows shutdown without relying on `SIGTERM`.
- `src/federation/supervisor.py`:
  - `_is_owned_node_process()` verifies `ExecutablePath` (when provided) and `CommandLine` (`src.federation.node` + `node_id`) via `Get-CimInstance Win32_Process`.
  - `stop_node()` writes `database/shutdown.request` atomically with `launch_id`, waits up to `timeout_s` for exit and port release, and only falls back to `os.kill(pid, signal.SIGTERM)` after re-verifying process ownership.
- `scripts/verify_four_process_runtime.py`: Added end-to-end 4-process runtime verification script.

## Remaining Limitations

- Local single-host loopback deployment only (shared Windows user DPAPI scope).
- Interactive Federation Center browser acceptance was `NOT RUN` in this session.
- Phase 8.2 (hospital-local image intake/datasets and federated image training) has not started.
