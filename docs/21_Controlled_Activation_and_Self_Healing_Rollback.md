# 21. Controlled Model Activation and Autonomous Self-Healing Rollback (Phase 7.5.2)

## Architecture
- **`src/image_engine.py` (`ConfiguredResearchImageEngine`)**:
  - `swap_model(model, *, reason=None)` atomically replaces the serving `ResearchImageModel` under `self._lock`.
  - `set_failure_handler(handler)` registers the autonomous recovery callback.
  - When `model.predict(content)` raises an exception or returns a non-finite / out-of-range score, `apply()` disables `self._model`, **releases `self._lock`**, and invokes the recovery handler (`ModelActivationManager._on_runtime_failure`) to avoid lock-ordering deadlocks.
  - The response includes `self_healing_recovery` and refreshed `image_model` status.
- **`src/model_activation.py` (`ModelActivationManager`)**:
  - `_load_and_verify_bundle()` strictly requires `manifest.json`, `weights.pt`, matching registry `weights_sha256`, disease compatibility, successful `ResearchImageModel.load()`, and a deterministic 32×32 PNG smoke test returning a finite `[0, 1]` score.
  - `activate()` and `rollback()` load and verify the candidate **before** swapping or updating SQLite; if DB persistence fails after swapping, the previous runtime model is restored so runtime and database identities cannot diverge.
  - `handle_technical_failure()` ignores stale failure notifications (`failed_model_id != active_model_id`), quarantines the failing model (`integrity_failed`), verifies & restores the previous approved model (or marks status `unavailable` and clears runtime if no backup exists), and records `model_incidents` and `model_activation_history`.
  - `attach_engine(engine, restore_persisted=True)` hooks the failure handler and runs `restore_on_startup()` to reload persisted active models across restarts.
- **Dashboard & Health**:
  - `frontend/src/components/ModelOperations.jsx` displays registered vs runtime model identity, consistency badge, previous verified backup, approved candidates with Preflight/Activate, manual rollback with required reason, incidents, and history.
  - `frontend/src/health.js` adds the `Model activation & self-healing` indicator row.

## Measured Self-Healing Execution Evidence (Isolated PyTorch Test)
Source: `.\.venv\Scripts\python.exe -m pytest tests/test_self_healing_runtime.py -s -q` (`1 passed in 8.12s`).

| Measurement | Observed Value |
|---|---:|
| Model A activation + smoke test | 122.4 ms |
| Model A baseline inference | 12.0 ms |
| Model B activation + smoke test | 56.7 ms |
| NaN failure detection + quarantine + rollback to Model A | 69.4 ms |
| Post-recovery inference (restored Model A) | 10.5 ms |
| Runtime/DB identity consistent after recovery | Yes |

*Note: Controlled experimental test using an isolated copy of `artifacts/pneumonia-public-v2` (Model A) and a freshly initialized compatible `fixture_only=True` PyTorch bundle (Model B). Original model artifacts were never modified.*
