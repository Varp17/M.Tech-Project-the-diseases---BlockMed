# 34. Federation Runtime and Process Lifecycle (Phase 8.1.3B)

## Process Ownership & Duplicate Startup Protection (`src/federation/node.py`)
- `run_node()` binds the loopback HTTP listener (`start_node_http_server()`) **before** writing `node.pid` or `node.meta.json`.
- A duplicate startup or port conflict fails immediately without overwriting or deleting a running node's metadata.
- `node.meta.json` stores `node_id`, `site_name`, `pid`, `host`, `port`, `launch_id`, `executable`, and `started_at` via atomic `os.replace()`.
- Shutdown removes `node.pid` and `node.meta.json` **only if** the stored `launch_id` still matches the exiting process.

## Process Supervisor (`src/federation/supervisor.py`)
Supports `start`, `stop`, `restart`, and `status` (with optional `--node-id`):
```powershell
.\.venv\Scripts\python.exe -m src.federation.supervisor status
.\.venv\Scripts\python.exe -m src.federation.supervisor start
.\.venv\Scripts\python.exe -m src.federation.supervisor restart --node-id research-site-b
.\.venv\Scripts\python.exe -m src.federation.supervisor stop
```
- Ownership verification uses `Get-CimInstance Win32_Process` on Windows (checking `src.federation.node` and `node_id` in command line) and `/proc/<pid>/cmdline` on POSIX.
- Stale/unrelated PID files are safely removed without terminating unrelated processes.
- Logs are written to `data/federation/<site>/logs/node.log`.

## Truthful Health States (`src/federation/node_registry.py`)
- Added `last_health_check_at`, `health_reachable`, and `health_latency_ms` columns to `federation_nodes`.
- A node with a fresh heartbeat but `health_reachable == 0` reports `DEGRADED` rather than `ONLINE`.
- Pending approval, suspension, stale heartbeat (≥30s), and offline (≥60s) remain distinct states.
