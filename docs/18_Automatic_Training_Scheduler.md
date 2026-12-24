# BlockMed Phase 7.2 — Automatic Training Scheduler & Continuous Learning Engine

**Date:** 2026-12-17  
**Modules:** `src/training_scheduler.py`, `src/image_training.py`, `frontend/src/components/TrainingCenter.jsx`, `frontend/src/health.js`

---

## 1. Architecture & Trigger Modes
- **`AutomaticTrainingScheduler`** (`src/training_scheduler.py`): Persistent SQLite-backed scheduler (`training_scheduler_config`, `training_scheduler_state`, `training_scheduler_decisions`, `trained_record_fingerprints`).
- **Disabled by default:** Must be explicitly enabled by an administrator (`POST /api/scheduler/enable`).
- **Trigger Modes:** `manual`, `threshold`, `daily`, `weekly`, `threshold_and_window`.
- **New-Data Tracking:** Tracks `newly_approved`, `corrected_labels`, `withdrawn_or_revoked`, and `previously_trained_unchanged` using `trained_record_fingerprints` and deterministic `dataset_fingerprint` hashing so unchanged datasets never re-trigger training.
- **Resource Protection:** Checks free disk space (`min_free_disk_mb`) and available RAM (`min_free_ram_mb`), deferring gracefully when resources are low.
- **Atomic Candidate Publication:** `ImageTrainingManager` stages candidate artifacts in `.staging-<job_id>-*`, re-verifies cancellation and snapshot validity, and atomically publishes via `os.replace`.

## 2. API Endpoints
- `GET /api/scheduler/status` (`admin`, `reviewer`, `researcher`, `viewer`)
- `GET /api/scheduler/config` (`admin`, `reviewer`, `researcher`, `viewer`)
- `PUT /api/scheduler/config` (`admin`)
- `POST /api/scheduler/enable` (`admin`)
- `POST /api/scheduler/disable` (`admin`)
- `POST /api/scheduler/check` (`admin`)
- `POST /api/scheduler/dry-run` (`admin`, `reviewer`, `researcher`)
- `GET /api/scheduler/history` (`admin`, `reviewer`, `researcher`, `viewer`)
- `GET /api/scheduler/readiness` (`admin`, `reviewer`, `researcher`, `viewer`)

## 3. Limitations
- Independent final test-set evaluation (Phase 7.3) and controlled model activation/rollback (Phase 7.4–7.5) are not yet implemented.
