# 23. Complete ML Lifecycle Integration and Acceptance (Phase 7.6)

## Critical Defects Resolved
1. **Candidate manifest incompatibility (`ValueError: Missing official split provenance`)**:
   - `src/image_training.py` now computes authentic `split_counts` (`images`, `patients`, `positive`, `negative`) for `train`, `validation`, and `test` directly from the immutable snapshot records and writes them into `manifest["training"]["split_counts"]`.
   - `src/image_model.py` keeps strict validation for `public_benchmark` and legacy bundles unchanged, while allowing governed snapshot candidates (`snapshot_id` present, `data_source == "reviewed_real_image_annotations"`) to have `validation.images >= 1` and `test.images >= 0` (since held-out test sets remain separate from training snapshots) while still requiring `train` to have both classes and `>= 2` distinct patients.
   - `src/image_training.py` loads every staged bundle via `ResearchImageModel.load(staging_dir)` and runs a deterministic 32×32 PNG smoke test **before** atomic publication from staging to `artifacts/candidates/`.
2. **Archived model startup restoration**:
   - `ModelActivationManager.restore_on_startup()` now requires `rec["status"] == "approved"` before restoring any persisted active model.
   - Archived, rejected, or quarantined models cannot be reloaded on startup; the manager attempts recovery or transitions to `unavailable` and clears the runtime engine.
   - `handle_technical_failure()` preserves `archived` and `rejected` registry statuses instead of overwriting them with `integrity_failed`.

## Verification Results (Phase 7.6)
- **Backend lifecycle / governance / self-healing suite**:
  `.\.venv\Scripts\python.exe -m pytest tests/test_complete_ml_lifecycle.py tests/test_self_healing_runtime.py tests/test_model_activation.py tests/test_model_registry.py tests/test_model_evaluation.py tests/test_training_scheduler.py tests/test_governed_image_training.py -q` → **16 passed in 46.82s**
- **Frontend unit tests**: `node --test frontend/tests/*.test.js` → **17 passed, 0 failed**
- **Blockchain contract tests**: `node --test blockchain/tests/*.test.mjs` → **4 passed, 0 failed**
- **Integrated research launcher check**: `.\.venv\Scripts\python.exe start.py --research-stack --check` → **Exited 0** (`Runtime and dashboard build verified.`)
- **NOT RUN in this turn**: Interactive browser QA screenshots, full repo-wide `pytest -q`, and separate multi-trial HTTP `/api/predict-image` benchmark CSV/JSON.

## Known Limitations
- Separate local hospital training processes, federated image weight aggregation, and distribution belong to **Phase 8**.
- Blockchain-controlled model governance belongs to **Phase 9**.
- All results remain research-only and unvalidated for clinical use.
