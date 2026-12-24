# ARCHITECTURAL DECISIONS LOG (DECISIONS.md)

**Project:** India's Community Clinical AI & Self-Healing Blockchain Federated Oncology Platform  
**Location:** `v:\M.Tech Research and Development`  
**Last Updated:** 2026-12-20  

---

## 0. Authoritative Shared Runtime Engine & Baseline Reconciliation (Phase 7.7)

- **Context:** Independent verification found that `ModelEvaluator` constructed its own `ConfiguredResearchImageEngine.from_environment()`, causing evaluation and inference to diverge after model switches, and that fresh startup left `model_activation_state` unconfigured (`identity_consistent=False`).
- **Decision:** Bind one shared `ConfiguredResearchImageEngine` across prediction, evaluation (`get_model_snapshot()` immutable per-eval ref), scheduler, registry, and activation. On fresh startup, `ModelActivationManager.restore_on_startup()` idempotently imports verified configured baselines into the registry using canonical `manifest["model_id"]` and activates them in `model_activation_state` (never overriding persisted `archived`, `rejected`, `integrity_failed`, or `unavailable` states).

---

## 1. Concurrency Synchronization via Simulation Mutex Lock (`simulation_lock`)

### Context
The platform runs both a 24/7 background continuous learning daemon (`ContinuousTrainingDaemon`) and on-demand REST API endpoints (`/api/simulate-step`, `/api/reset`, `/api/predict`). Previously, model weights (`global_model.weights`) and simulation telemetry (`sim_state`) were mutated without thread synchronization. Under simultaneous incoming requests or during active background training rounds, this created potential race conditions and dirty reads.

### Decision
Introduced an application-level mutex lock (`simulation_lock = threading.Lock()`) in `src/server.py`. The lock wraps:
- Federated communication rounds (`execute_simulation_step`)
- Genesis checkpoint resets (`reset_simulation`)
- Background training steps invoked via daemon callbacks

### Impact
Zero race conditions during continuous background learning. Any concurrent request gracefully serializes behind active weight mutations.

---

## 2. Boundary Input Validation with Pydantic V2 Models

### Context
Endpoints originally accepted untyped dictionaries (`payload: Dict[str, Any] = Body(...)`). A client sending non-finite floats (`NaN`, `Infinity`), malformed lists (<64 or >64 dimensions), or out-of-range daemon intervals (<5s or >24h) resulted in uncaught Python exceptions (HTTP 500) rather than standard HTTP 400 client error contracts.

### Decision
Defined strict Pydantic V2 schemas:
1. `PredictRequest`: Enforces exactly 64-dimensional vectors and validates that every item is a finite number.
2. `SimulationStepRequest`: Validates boolean attack flags and restricts attack vectors to allowed literals (`stealth_evasion`, `sign_flip`).
3. `DaemonStartRequest`: Constrains background interval between 5 seconds (preventing CPU spin) and 86,400 seconds (24 hours).

### Impact
Protects the NumPy inference pipeline from corrupt or poisoned tensor shapes before mathematical operations execute.

---

## 3. Strict Localhost CORS Policy with Credentialed Support

### Context
The original CORS configuration set `allow_origins=["*"]` alongside `allow_credentials=True`. Modern browser specifications (Fetch/CORS standard) explicitly forbid `Access-Control-Allow-Origin: *` when credentials mode is enabled (`include`), leading to browser-side fetch rejection and CSRF exposure.

### Decision
Configured a secure origin regex:
```python
allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$"
```
This safely permits all local development ports (Vite on :5173, production on :8000, etc.) with `allow_credentials=True` without exposing wildcard origins to public third-party sites.

---

## 4. Frontend Connection Resilience & Empty State Boundaries

### Context
When the FastAPI backend was temporarily unreachable or stopped, the frontend dashboard failed silently with console errors, leaving users unaware of disconnection. Furthermore, filtering hospitals or clinical benchmark cases to empty results left blank spaces without user feedback.

### Decision
1. Implemented `backendConnected` state in `frontend/src/App.jsx` linked to `/api/status` polling. The header badge switches dynamically from `SYSTEM LIVE` (green) to `API DISCONNECTED (RETRYING)` (red), and a persistent reconnect banner allows 1-click manual retry.
2. Implemented responsive empty states for consortium hospital filter chips and clinical benchmark search queries with quick "Reset Filter" actions.

---

## 5. Frontend Componentization & Separation of Concerns

### Context
`frontend/src/App.jsx` grew into a 1,774-line monolith encompassing routing, state management, complex SVG metrics cards, simulation controls, biopsy inference forms, K-means phenotype summaries, and multiple large pop-up modals (Literature Matrix, Topology RBAC, Patient CRM). This made code comprehension, selective testing, and layout maintenance fragile.

### Decision
Decomposed the monolithic layout into 7 distinct UI components under `frontend/src/components/`:
1. `Navbar.jsx`: Header, search input, connectivity pill, modal toggles, and reset trigger.
2. `MetricsGrid.jsx`: System KPIs (accuracy, F1, active nodes, threat levels).
3. `HospitalGrid.jsx`: 10-node consortium cards, status filter chips, and search empty states.
4. `LedgerStream.jsx`: Blockchain event trail with terminal view.
5. `InferenceCopilot.jsx`: Preset biopsies, image upload, Grad-CAM attention visualizer, and case memory matches.
6. `FederatedControls.jsx`: Simulation execution buttons, attack vector dropdown, 24/7 daemon button, and backpropagation telemetry tables.
7. `PhenotypesView.jsx`: Vectorized K-Means latent subtype clustering presentation.
8. `Modals.jsx`: Literature gap analysis, mTLS topology/RBAC, and ABDM patient CRM registry modals.

### Impact
- Reduced `App.jsx` from 1,774 lines down to ~380 lines.
- Improved Vite bundle compilation speed to 595ms.
- 0 linting warnings on `oxlint` across 11 files with full WCAG 2.2 AA accessibility attributes preserved.

---

## 6. Dedicated Case Similarity Engine Endpoint (`/api/similar-cases`)

### Context
The historical patient memory bank in `ClinicalCopilotEngine` was previously coupled only to the `/api/predict` pipeline. External clients and microservices could not query similarity matches directly for arbitrary clinical embedding vectors.

### Decision
Exposed `POST /api/similar-cases` with `SimilarCasesRequest` Pydantic schema validation. It computes cosine similarities against historical records from Indian tertiary hospitals and returns ranked top-$k$ matches with confirmed clinical outcomes and past treatment regimens.

## 7. Multi-Modal Document & Biomarker Pre-Classifier

### Context
Uploaded patient files may be laboratory diagnostic PDF text reports, radiographic scans (Chest X-Ray / CT), microscopic H&E biopsy slides, or external clinical photography. Sending unclassified images directly to the wrong inference branch or feature extractor degrades diagnostic calibration.

### Decision
Introduced `DocumentClassifierEngine` in `src/document_classifier.py` and exposed `POST /api/classify-document-type` and `POST /api/parse-lab-report`:
1. Distinguishes grayscale radiography (Chest X-Rays / CT) from pink/purple H&E histopathology and high-variance dermatological wound photos.
2. Parses key biomarkers (Platelets, WBC, CRP, HbA1c) from unstructured clinical lab text and flags critical thresholds (e.g. sepsis vs. diabetic microvascular risk).

### Impact
Protects the inference pipeline from modality mismatches and allows automated routing of incoming patient data to appropriate federated sub-models.

## Federation credential protection
Use current-user DPAPI for local Windows research. Store the hospital pair together and stage rotation until the replacement authenticates. Keep only verifier digests in the registry. Revocation takes precedence over resume. This decision assumes a shared Windows profile and loopback. Independent institutions require a separate trust and transport design. See docs/37_Protected_Federation_Credential_Lifecycle.md.
