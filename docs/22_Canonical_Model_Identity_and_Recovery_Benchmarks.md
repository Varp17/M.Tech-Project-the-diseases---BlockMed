# 22. Canonical Model Identity and 30-Trial Self-Healing Benchmarks (Phase 7.5.3)

## Architectural Corrections
- **Canonical `model_id` (`src/model_registry.py`)**: `register_candidate()` reads and preserves `manifest["model_id"]` as the registry `model_id` instead of overwriting it with `{disease}-{version}-{job_id[:8]}`.
- **Strict Identity Consistency (`src/model_activation.py`)**:
  - `_load_and_verify_bundle()` asserts `loaded.model_id == rec["model_id"]` before swapping; mismatches abort activation with HTTP 400.
  - `activate()` asserts `identity_consistent == True` whenever an engine is attached.
- **Removed `approval_notes` Fixture Heuristic**: Replaced free-text note inspection with an explicit test-only `allow_fixture_bundles: bool = False` keyword parameter on `ModelActivationManager`.
- **Generation-Safe Stale Failure Isolation (`src/image_engine.py`, `src/model_activation.py`)**: Added monotonic `activation_generation` incremented on every activation/rollback/recovery. Delayed failure callbacks carry `(disease, failed_model_id, reason, failed_generation)` and are ignored if either model ID or generation does not match the currently active state.
- **Persisted `unavailable` Protection**: `restore_on_startup()` clears the runtime engine when the persisted state is `unavailable`, preventing an environment-configured model from silently reactivating.

## 30-Trial Controlled Self-Healing Benchmark
- Script: `experiments/benchmark_self_healing.py`
- Raw trials: `experiments/reports/self_healing_trials.csv`
- Summary JSON: `experiments/reports/self_healing_summary.json`
- Environment: Python `3.14.5`, PyTorch `2.14.1+cpu`, Windows 11, 12 CPU threads.
- Outcome: **30 / 30 (100.0%)** successful autonomous recoveries; `identity_consistent = True` and valid post-recovery prediction in every trial.

| Metric (ms) | Mean | Median | Std | Min | Max | p95 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline inference | 7.490 | 7.438 | 0.855 | 5.736 | 10.074 | 8.626 |
| Candidate activation + smoke test | 45.344 | 38.849 | 12.885 | 31.761 | 88.787 | 65.962 |
| Candidate inference | 7.954 | 7.554 | 2.526 | 3.833 | 18.742 | 10.915 |
| Autonomous recovery (detect + quarantine + rollback) | 62.534 | 56.506 | 24.197 | 48.198 | 171.229 | 97.843 |
| Post-recovery inference | 8.086 | 7.763 | 1.726 | 6.541 | 16.075 | 9.901 |

*Disclaimer: Controlled local engineering experiments using isolated copies of `artifacts/pneumonia-public-v2` (Model A), freshly initialized `fixture_only=True` compatible PyTorch bundles (Model B, seeds 1001–1030), and injected NaN inference failures. Not a multi-hospital or clinical production benchmark.*
