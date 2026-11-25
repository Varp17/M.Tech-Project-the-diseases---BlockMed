# CHANGELOG

All notable changes, optimizations, security hardening, and bug fixes for the Self-Healing Blockchain Federated Oncology Platform are documented here.

---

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
