# 29. Application-Level Recovery Benchmarks (Phase 7.8)

## Experimental Setup
- **Script:** `experiments/benchmark_ml_lifecycle.py`
- **Raw data:** `experiments/reports/ml_lifecycle_trials.csv`
- **Summary JSON:** `experiments/reports/ml_lifecycle_acceptance.json`
- **Environment:** Python `3.14.5`, PyTorch `2.14.1+cpu`, Windows 11 (`Windows-11-10.0.26300-SP0`), 12 CPU threads.
- **Methodology:** 1 warm-up trial (excluded) + **30 timed trials** through FastAPI `TestClient` hitting `POST /api/predict-image` against isolated temporary SQLite databases, isolated copies of `artifacts/pneumonia-public-v2` (Model A), and freshly initialized compatible `fixture_only=True` PyTorch bundles (Model B, seeds `2001–2030`). Failure injection replaced `engine._model.predict` with a NaN return value in-memory.

## Results (30/30 = 100.0% Autonomous Recoveries)
All 30 trials achieved `recovered=True`, `identity_consistent=True`, `runtime_eval_consistent=True`, and valid post-recovery prediction returning Model A's canonical `model_id`.

| Metric (ms) | Mean | Median | Std | Min | Max | p95 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline HTTP inference | 314.183 | 192.048 | 366.458 | 21.844 | 1368.453 | 1217.495 |
| Candidate activation + smoke test | 252.249 | 142.601 | 238.170 | 73.961 | 1023.067 | 773.706 |
| Candidate HTTP inference | 292.985 | 111.386 | 546.830 | 11.665 | 2382.427 | 1431.720 |
| Autonomous recovery via HTTP | 211.610 | 160.228 | 158.045 | 90.850 | 795.528 | 558.070 |
| Post-recovery HTTP inference | 126.855 | 63.897 | 146.425 | 15.968 | 566.466 | 429.005 |

## Comparison with Engine-Level Benchmark (Phase 7.5.3)
| Benchmark | Median Recovery (ms) | p95 Recovery (ms) | Success Rate |
|---|---:|---:|---:|
| Engine-level (`engine.apply()`, 30 trials) | 56.506 | 97.843 | 30/30 (100%) |
| Application HTTP-level (`POST /api/predict-image`, 30 trials) | 160.228 | 558.070 | 30/30 (100%) |

*Disclaimer: Controlled local single-machine experiments using isolated fixtures. Not a multi-hospital network benchmark or clinical validation result. Higher tail variance on HTTP trials reflects concurrent CPU scheduling and Windows filesystem temp-dir I/O.*
