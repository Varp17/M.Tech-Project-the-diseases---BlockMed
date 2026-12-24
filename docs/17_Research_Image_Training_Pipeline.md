# BlockMed Phase 7.1 — Research ML Training Pipeline & Dataset Loader

**Date:** 2026-12-17  
**Modules:** `src/image_training.py`, `frontend/src/components/TrainingCenter.jsx`, `frontend/src/health.js`

---

## 1. Architecture & Governed Dataset Loading
- **`GovernedDatasetLoader`** (`src/image_training.py`): Loads immutable snapshots by `snapshot_id`, verifies `verify_snapshot(snapshot_id)["valid"]` before loading, verifies individual stored PNG SHA-256 hashes, checks active `approved` + `authorized` status, excludes `test` split from training and early stopping, and enforces `train` class balance (`0` and `1`).
- **`ImageTrainingManager`**: Persists jobs in `image_training_jobs` (SQLite), marks interrupted jobs on restart, prevents concurrent active jobs (`409 Conflict`), runs PyTorch CPU/CUDA training in a background daemon thread, re-verifies snapshot validity before publishing, and writes atomic candidate bundles to `artifacts/candidates/<disease>/<job_id>/` (`weights.pt`, `manifest.json`, `training_history.json`, `configuration.json`, `dataset_provenance.json`, `integrity.json`).
- **Active Model Preservation:** Candidate models never automatically replace `research_image_engine`.

## 2. API Endpoints
- `GET /api/training/readiness` (`admin`, `reviewer`, `researcher`, `viewer`)
- `POST /api/training/jobs` (`admin`, `researcher`)
- `GET /api/training/jobs` (`admin`, `reviewer`, `researcher`, `viewer`)
- `GET /api/training/jobs/{job_id}` (`admin`, `reviewer`, `researcher`, `viewer`)
- `POST /api/training/jobs/{job_id}/cancel` (`admin`, `researcher`)
- `GET /api/training/jobs/{job_id}/metrics` (`admin`, `reviewer`, `researcher`, `viewer`)
- `GET /api/training/jobs/{job_id}/artifacts` (`admin`, `reviewer`, `researcher`, `viewer`)

## 3. Limitations
- Automatic training scheduling (Phase 7.2), independent final test evaluation (Phase 7.3), and model promotion/rollback (Phase 7.4–7.5) are not yet implemented.
