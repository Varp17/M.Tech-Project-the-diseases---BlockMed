# 26. Platform Stabilization and Acceptance Report (Phase 7.7)

## Summary of Fixes
1. **Shared Authoritative Runtime Engine** (`src/model_evaluation.py`, `src/training_scheduler.py`, `src/server.py`, `src/image_engine.py`):
   - Eliminated duplicate `ConfiguredResearchImageEngine.from_environment()` instantiation in `ModelEvaluator`.
   - `ModelEvaluator` now binds the exact same `research_image_engine` instance via `attach_engine()` and captures an immutable `(model, generation)` snapshot during evaluation via `get_model_snapshot()`. If the active model changes mid-evaluation, the comparison records `active_model_changed_during_eval: true` and returns `INSUFFICIENT_EVIDENCE`.
   - `AutomaticTrainingScheduler` reuses the shared `get_model_evaluator()` / `get_model_registry()` instances on the default DB (or injected instances in isolated tests).
   - `/api/status` exposes `evaluation_engine` and `model_activation` fields (`same_inference_and_eval_engine`, `runtime_evaluation_consistent`, `evaluation_model_id`, `evaluation_available`), surfaced in `frontend/src/health.js`.
2. **Startup Baseline Reconciliation** (`src/image_model.py`, `src/model_registry.py`, `src/model_activation.py`):
   - `ResearchImageModel.load()` stores `bundle_dir`.
   - `ModelRegistry.import_baseline()` idempotently registers verified configured baselines using canonical `manifest["model_id"]` without duplicating entries or overriding `archived`/`rejected`/`integrity_failed` statuses.
   - `ModelActivationManager.restore_on_startup()` reconciles a fresh installation's configured baseline into `model_activation_state` (`status='active'`, `activation_generation=1`), achieving `identity_consistent=True` on first boot.
   - `ModelRegistry.register_candidate()` strictly rejects missing, corrupt, or mismatched `manifest.json` instead of inventing fallback `model_id` strings.
3. **Repeatable Verification Utility** (`scripts/verify_platform.py`):
   - Added `--quick` (read-only dependency, frontend dist, baseline bundle integrity, and shared-engine contract check) and `--full` (adds pytest, frontend unit tests, blockchain tests, lint, build, and `start.py --research-stack --check`).

## Known Remaining Gaps (Out of Scope for Phase 7.7)
- Multi-process hospital clients and federated image weight aggregation (**Phase 8**).
- Blockchain-controlled image model promotion/governance (**Phase 9**).
- Interactive multi-role browser QA screenshots for Model Evaluation, Model Registry, and Model Operations tabs.
- Clinical validation & institutional hospital/FHIR credentials (external dependencies).
