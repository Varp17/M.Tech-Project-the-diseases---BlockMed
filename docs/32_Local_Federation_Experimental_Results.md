# 32. Local Federation Experimental Results (Phase 8.1)

## Three-Node Multi-Process Demonstration
- **Script:** `scripts/run_federation_demo.py`
- **Artifacts:** `experiments/reports/federation_nodes_trials.csv`, `experiments/reports/federation_nodes_summary.json`
- **Topology:** 1 coordinator (`PID 6104`, port `8190`) + 3 independent OS-process nodes (`research-site-a:8101`, `research-site-b:8102`, `research-site-c:8103`) using isolated temp storage and short demo thresholds (`stale=2.0s`, `offline=4.0s`, `heartbeat=0.8s`).

| Measurement | Observed Value |
|---|---:|
| Distinct OS node PIDs | 3 |
| Node startup & registration | 2.726 s |
| Node B offline detection (after terminate) | 3.905 s |
| Node B reconnection (using persisted token) | 3.397 s |
| Node B PID before → after restart | `36912` → `9048` |
| Final online nodes | 3 / 3 |

## Automated Test Evidence
- `.\.venv\Scripts\python.exe -m pytest tests/test_federation_nodes.py -q` → **1 passed in 3.94s**
- `node --test frontend/tests/*.test.js` → **17 passed, 0 failed**
- `oxlint` → **0 warnings, 0 errors**; `vite build` → **2.25s**
