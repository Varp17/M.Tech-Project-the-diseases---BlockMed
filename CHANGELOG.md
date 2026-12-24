# CHANGELOG

All notable changes, optimizations, security hardening, and bug fixes for the Self-Healing Blockchain Federated Oncology Platform are documented here.

---

## [2.9.0] - 2026-12-20 (Phase 7.8 Final Local Product Acceptance & Windows Verification)

- Fixed `scripts/verify_platform.py` Windows `npm.cmd`/`npx.cmd` executable resolution (`DEF-013`), added unbuffered per-stage progress, timeouts, continued execution after stage failures, and consolidated JSON/CLI reporting.
- Added `VERIFY_PLATFORM.bat` and `STOP_RESEARCH.bat` Windows launchers (safe port-filtered shutdown preserving user DBs and blockchain state).
- Captured `activation_generation` atomically in `src/image_engine.py` and guarded `/api/predict-image` provenance in `src/server.py` with `registry_identity_matches_prediction` (`DEF-014`).
- Added `tests/test_production_predict_recovery.py` verifying the real `src.server:app` `/api/predict-image` endpoint and idempotent baseline reconciliation across two independent OS subprocesses.
- Executed 30-trial (+1 warm-up) application-level HTTP recovery benchmark (`experiments/benchmark_ml_lifecycle.py` -> `ml_lifecycle_trials.csv`, `ml_lifecycle_acceptance.json`): 30/30 (100%) recovered, median 160.228 ms (`DEF-016`).
- Added research lifecycle banner (`Contribute → Review → Train → Evaluate → Approve → Activate → Monitor`) and sanitized **Export diagnostics** button in `frontend/src/components/SystemHealth.jsx`.
- Updated `docs/25_Project_Defect_Register.md` and added `docs/27_Final_Local_Product_Acceptance.md`, `docs/28_Browser_Workflow_Verification.md`, and `docs/29_Application_Level_Recovery_Benchmarks.md`.

## [2.8.0] - 2026-12-20 (Phase 7.7 Stabilization, Runtime Sync & Baseline Reconciliation)

- Eliminated duplicate `ConfiguredResearchImageEngine.from_environment()` instantiation in `src/model_evaluation.py`; `ModelEvaluator` now binds the authoritative shared `research_image_engine` and captures immutable `(model, generation)` snapshots during evaluation.
- Wired `AutomaticTrainingScheduler` to reuse shared `get_model_evaluator()` and `get_model_registry()` instances on the default DB (keeping isolated instances for unit tests).
- Added `ResearchImageModel.bundle_dir`, `ModelRegistry.import_baseline()` (idempotent, canonical `model_id`), and fresh-startup baseline reconciliation in `ModelActivationManager.restore_on_startup()` (`identity_consistent=True` on first boot).
- Hardened `ModelRegistry.register_candidate()` to reject missing, corrupt, or mismatched `manifest.json` instead of inventing fallback `model_id` identifiers.
- Exposed `evaluation_engine`, `same_inference_and_eval_engine`, and `runtime_evaluation_consistent` in `/api/status` and `frontend/src/health.js`.
- Added `scripts/verify_platform.py` (`--quick` / `--full`), `tests/test_complete_ml_lifecycle.py` acceptance coverage, and `docs/24_Requirements_Traceability_and_Gap_Analysis.md`, `docs/25_Project_Defect_Register.md`, `docs/26_Platform_Stabilization_and_Acceptance.md`.

## [2.7.0] - 2026-12-17 (Phase 7.2 Automatic Training Scheduler & Continuous Learning)

- Hardened Phase 7.1.1 in `src/image_training.py`: atomic staging-directory candidate publication (`os.replace`), DB-level `BEGIN IMMEDIATE` concurrency lock, and cancellation checks during validation and before publication.
- Added `src/training_scheduler.py` (`AutomaticTrainingScheduler`) with SQLite persistence, configurable trigger modes, new-data/fingerprint tracking, resource protection (disk/RAM), automatic snapshot creation, bounded retries, and `/api/scheduler/*` endpoints.
- Added Continuous Learning scheduler controls, threshold progress bar, decision log, and live SVG loss/accuracy charts to `TrainingCenter.jsx`, plus scheduler/heartbeat indicators in `health.js`.
- Added `tests/test_training_scheduler.py` (including actual missing-validation rejection and end-to-end automatic training) and `docs/18_Automatic_Training_Scheduler.md`.

## [2.6.1] - 2026-12-17 (Phase 7.1.1 Training Pipeline Hardening)

- Removed fallback substitution of training metrics for missing validation metrics; `load_snapshot_dataset` now requires `len(val_x) >= 1`.
- Added full parent model integrity verification (`manifest_model_id`, `disease`, `architecture`, and `weights_sha256`) before loading fine-tuning weights.
- Replaced full-dataset evaluation with batched `_evaluate_batched` inference (`min(batch_size, 32)`) to bound memory usage.
- Hardened `get_artifacts()` to verify exact expected bundle files, `manifest_model_id`, and `weights_sha256` against `integrity.json`.
- Completed signed-in browser verification of **Training Center** and **System health** on desktop and mobile viewports.

## [2.6.0] - 2026-12-17 (Phase 7.1 Research Image Training Pipeline)

- Added `src/image_training.py` with `GovernedDatasetLoader`, `ImageTrainingManager`, and `/api/training/*` endpoints.
- Added `frontend/src/components/TrainingCenter.jsx` and extended `frontend/src/health.js` with live image-training status.
- Added `tests/test_governed_image_training.py` and `docs/17_Research_Image_Training_Pipeline.md`.

## [2.5.2] - 2026-12-17 (Phase 6.2 Final Readiness & Authorization)

- Removed unconditional research authorization on upload (`src/image_intake.py`); ingested images now start with `research_authorization.status = "pending"`.
- Added explicit `POST /api/governance/authorization/{intake_id}/authorize` (`admin`/`reviewer`) requiring `source` and `evidence`, and updated `Image Inspector` in `DatasetManagement.jsx` with authorization confirmation controls.
- Updated `create_snapshot` and `health_summary()` in `src/dataset_governance.py` to compute `split_class_distribution` per split and require both classes (`0` and `1`) within the `train` partition itself, plus independent `readiness_by_disease`.
- Verified `tests/test_dataset_governance.py` (5 passed), `tests/test_image_intake.py` + full suite (160 passed), 17 frontend tests, `oxlint` (0 warnings/errors), `vite build`, and `start.py --research-stack --check`.

## [2.5.1] - 2026-12-17 (Phase 6.1 Hardening)

- Training readiness now requires an existing, valid, verified dataset snapshot with `train_count > 0`, both classes (`0` and `1`) represented, and `integrity_failures == 0`.
- Public benchmark holdout leakage detection now fails closed when `pneumoniamnist.npz` is missing, incomplete, or corrupted.
- Added explicit `research_authorization` provenance (`status`, `source`, `authorized_by`, `authorized_at`) and `POST /api/governance/authorization/{intake_id}/revoke` with backward-compatible SQLite migrations.
- Strengthened `verify_snapshot` to detect `outdated_records` (changed `reference_label`, `revision`, `review_status`, or `research_auth_status`).
- Verified 160 Python tests, 17 frontend tests, `oxlint` (0 warnings/errors), `vite build`, and `start.py --research-stack --check`.

## [2.5.0] - 2026-12-17

- Added Phase 5 local research image intake (`src/image_intake.py`, `frontend/src/components/ImageIntake.jsx`) with format/dimension/size validation, EXIF scrubbing, raw + pixel duplicate detection, `pending_review` provenance persistence, and strict isolation of inference-only uploads.
- Added Phase 6 image review, dataset governance, and training readiness (`src/dataset_governance.py`, `frontend/src/components/DatasetManagement.jsx`, `frontend/src/health.js`):
  - 6-state review workflow with self-approval prevention, optimistic concurrency (`revision`), and disease-specific label definitions.
  - 9-point centralized training eligibility engine and PneumoniaMNIST public benchmark holdout leakage guards.
  - Immutable versioned dataset snapshots (`manifest_sha256`), snapshot comparison, integrity verification, privacy-minimized export, and contribution withdrawal with snapshot invalidation and model-lineage flagging.
  - Extended System Health Center with live intake/review/eligibility/readiness indicators.
- See `docs/16_Dataset_Governance_and_Review.md`.

## [2.4.0] - 2026-11-19

- Enabled local account authentication, role enforcement, CSRF/origin controls,
  password rotation and server-attributed annotation review by default.
- Added permissioned local-EVM registry tests, deployment/anchor scripts and a
  verified read-only RPC adapter; no remote deployment or real funds.
- Added bounded read-only FHIR R4 access and offline research bundle export.
- Trained and evaluated a deduplicated public pediatric image baseline, with
  explicit research scope, source-case leakage audit and recorded limitations.
- Added genuine model-gradient Grad-CAM, account/security/integration UI, and
  authenticated desktop/mobile end-to-end verification.
- Validation: 149 Python tests, 14 Node frontend tests and four EVM tests pass.
  See `docs/15_Operational_Integrations_and_Image_Benchmark.md`.

## [2.3.0] - 2026-11-17

### Research integrity and recoverability
- Replaced unsupported uploaded-image diagnoses and fabricated Grad-CAM with
  explicit abstention. Synthetic predictions, cases, clusters and telemetry
  disclose their provenance; removed clinical/compliance claims.
- Separated training, reference, acceptance-validation and monitoring data.
  Added reproducible multi-seed synthetic experiments and discrimination,
  calibration, support and uncertainty metrics.
- Removed forced post-aggregation corruption and predetermined rollback claims.
  Simulated penalties require measured client-attribution evidence.
- Persisted immutable, hash-verified model snapshots and run state atomically.
  Restart resumes a certified run; reset preserves prior run artifacts.
- Fixed daemon stop/restart overlap, API input/context checks, bounded image
  uploads, and CPU-heavy image inspection outside the async event loop.

### Annotation data and interface
- Added transactional SQLite annotation review, history, optimistic revisions,
  pseudonymous patient/site IDs, image fingerprints and reviewed export.
  Reviewed split reservations survive edits/deletion; duplicate image references
  and conflicting patient identities are rejected.
- Added evaluation of externally generated image scores tied to reference
  revisions/hashes, with complete cohort checks and patient-cluster intervals.
- Fixed stale predictions, mismatched selected samples, overlapping polling,
  unsupported controls, action errors, navigation and modal focus handling.
- Lab extraction preserves comparators and explicit units without inferring
  disease; unsupported PDF extraction is reported clearly.
- Launcher binds locally, rebuilds current frontend source, and verifies the
  identity of the child API process before declaring readiness.

Implementation evidence and remaining model requirements are in
`docs/13_Engineering_Audit_and_Research_Plan.md`. Earlier entries describe the
prototype's historical behavior and do not establish clinical validation.

## [2.2.0] - 2026-11-01

### Multi-Modal Document & Biomarker Pipeline (Phase 3 Extension)
- **Document Pre-Classifier (`src/document_classifier.py`)**: Added `DocumentClassifierEngine` capable of distinguishing between:
  - `Type A`: Diagnostic Lab Report (PDF / plain text)
  - `Type B`: Radiographic Scan (Chest X-Ray / CT)
  - `Type C`: Microscopic Histopathology (H&E Whole Slide)
  - `Type D`: Clinical Photography (Dermal Lesion / Wound)
- **Automated Biomarker Extractor**: Built regex pattern matcher extracting Platelet Counts, C-Reactive Protein (CRP), Total Leukocyte Count (WBC), and Glycated Hemoglobin (HbA1c) with clinical status classification (`CRITICALLY LOW`, `ELEVATED INFLAMMATION`, `LEUKOCYTOSIS`).
- **New Endpoints**:
  - `POST /api/classify-document-type`
  - `POST /api/parse-lab-report`

### Architecture & Frontend Modularization
- **Componentized Monolithic `App.jsx`**: Decomposed the 1,774-line single-file React component into modular, testable UI components under `frontend/src/components/`:
  - `Navbar.jsx`: Brand, search bar, API connectivity pill, literature, topology, CRM modals, and simulation reset controls.
  - `MetricsGrid.jsx`: Real-time system performance, F1-scores, consortium health, and threat indicators.
  - `HospitalGrid.jsx`: Consortium node management, status filtering (honest, quarantined, compromised), and search.
  - `LedgerStream.jsx`: Blockchain cryptographic event ledger and block hash viewer.
  - `InferenceCopilot.jsx`: Biopsy presets, custom image upload, Grad-CAM attention heatmap, and historical case memory retrieval.
  - `FederatedControls.jsx`: Simulation stepping, Byzantine attack injection, continuous 24/7 daemon controls, and backprop telemetry table.
  - `PhenotypesView.jsx`: Unsupervised K-Means clustering discovery view.
  - `Modals.jsx`: LiteratureModal, TopologyModal, and CrmModal.
- **Frontend Performance**: Reduced build time to 653ms with 0 oxlint warnings or errors across 11 files.

### Machine Learning & Backend Hardening
- **Dedicated Case Similarity API**: Added `POST /api/similar-cases` to `src/server.py` backed by `SimilarCasesRequest` Pydantic validation (64-dimensional float bounds, finite numbers, top-$k$ validation).
- **Sub-Millisecond Clinical Memory Bank**: Verified top-$k$ cosine similarity matching across Indian tertiary hospital cancer registries (Tata Memorial, AIIMS, Apollo, Manipal, CMC Vellore, Ruby Hall).

### Testing & Verification
- **Expanded API Test Suite**: Added `test_api_similar_cases_endpoint` and `test_api_classify_document_type` in `tests/test_api_endpoints.py`.
- **100% Passing Test Rate**: 47 out of 47 tests passing across all 8 test suites.

---

## [2.1.0] - 2026-10-31

### Security & Backend Hardening
- **CORS Policy Hardening**: Replaced invalid wildcard `*` with credentials in `src/server.py` with safe `allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$"`.
- **Pydantic V2 Request Schemas**: Added `PredictRequest`, `SimulationStepRequest`, and `DaemonStartRequest` with field-level validators:
  - Guarded feature vectors against `NaN`, `Infinity`, and invalid dimensionality (!= 64).
  - Constrained continuous learning daemon interval between 5 seconds and 86,400 seconds.
- **Concurrency Mutex Lock**: Implemented `simulation_lock = threading.Lock()` around federated communication rounds (`execute_simulation_step`), genesis state resets (`reset_simulation`), and background daemon cycles, eliminating race conditions.
- **Numerical Loss Stability**: Hardened binary cross-entropy loss computation in `src/models.py` by clipping probability tensors to `[1e-12, 1.0 - 1e-12]`, preventing `NaN` or `-inf` outputs under extreme margin weights.
- **Dataset Partition Bounds Checking**: Added explicit boundary validation in `OncologyHospitalDataset.get_hospital_data` with descriptive error messages.
- **Deterministic Checkpoint Lineage Ordering**: Enforced chronological `round_num` sorting in `CheckpointManager.verified_history` for cryptographic audit export.
- **K-Means Final Centroid Re-Evaluation**: Evaluated exact within-cluster sum of squares (inertia) and assignments directly at final converged centroids in `UnsupervisedPhenotypeEngine.fit_kmeans`.
- **Economic Stake Invariant Protection**: Guarded against negative deductions in `HospitalClientNode.penalize_stake` to preserve contract staking balance integrity.

### Frontend UI/UX Refinement
- **Dynamic API Health Indicator**: Connected top-right system badge to live backend connectivity status (`SYSTEM LIVE • PORT 8000` vs. `API DISCONNECTED (RETRYING)`).
- **Network Disconnection Banner**: Added an alert banner with a 1-click "Retry Connection" action when the backend is unreachable.
- **Empty State UX**: Added clear empty state cards for consortium hospitals and clinical benchmark cases when filters or search queries return zero results.
- **Production Asset Build**: Rebuilt Vite production bundle cleanly (`index-Dh8HhgXD.js` / `index-NQmIDnCF.css`).

### Testing & Verification
- **New Test Suite**: Created `tests/test_security_and_validation.py` verifying:
  - Non-finite float / string / null rejection in `/api/predict`.
  - Feature vector dimension boundary enforcement.
  - Continuous learning daemon interval limits.
  - CORS headers with credentials.
  - Simulation mutex lock acquisition and mutual exclusion.
- **100% Clean Pass Rate**: 45 out of 45 tests passing in pytest with zero warnings and zero regressions.

## Phase 8.1.3B.3
Added protected Windows federation storage, interactive provisioning, recovery status and admin rotation and revocation. Retired the enrollment command-line token option. Added migration and restart tests. The combined federation and authentication run passed 29 tests.

## Federation Center component verification
Added Vitest, jsdom and React Testing Library as development dependencies. Run npm.cmd --prefix frontend test for both helper and component coverage. Successful actions now supersede in-flight reads, and failed approvals can be retried in the wizard. Shared eligibility checks exclude invalid and missing credential states.
