# BlockMed Phase 6 — Image Review, Dataset Governance & Training Readiness

**Date:** 2026-12-17  
**Module:** `src/dataset_governance.py`, `src/image_intake.py`, `frontend/src/components/DatasetManagement.jsx`

---

## 1. Database Schema & Backward-Compatible Migrations

All metadata is persisted in `BLOCKMED_DB_PATH` (`data/blockmed.sqlite3` by default) with automatic `PRAGMA table_info` / `ALTER TABLE` migrations on `image_intake`:

- **`image_intake` (extended columns):** `revision`, `reference_label`, `reference_standard`, `reviewed_by_username`, `reviewed_at`, `withdrawn_at`.
- **`image_review_history`:** Append-only audit log recording every intake, status transition, review decision, label correction, rejection reason, withdrawal reason, actor identity, and UTC timestamp.
- **`dataset_snapshots`:** Immutable versioned dataset manifests (`id`, `version`, `disease`, `modality`, `manifest_sha256`, `invalidated`, `invalidation_reason`, `invalidated_at`, `created_by_json`, `created_at`, `document`).
- **`dataset_snapshot_items`:** Normalized `(snapshot_id, intake_id)` index for fast withdrawal impact lookup.
- **`model_lineage_flags`:** Flags affected model lineage when a previously snapshotted record is withdrawn, explicitly noting that withdrawal does not automatically remove learned information from existing models.

---

## 2. API Endpoints

| Method & Path | Roles | Purpose |
|---|---|---|
| `GET /api/governance/label-definitions` | `admin`, `reviewer`, `researcher`, `viewer` | Disease-specific binary label definitions |
| `GET /api/governance/summary` | `admin`, `reviewer`, `researcher`, `viewer` | Intake/review/eligibility/readiness counts |
| `GET /api/governance/quality` | `admin`, `reviewer`, `researcher`, `viewer` | Integrity failures, leakage warnings, lineage flags |
| `GET /api/governance/history` | `admin`, `reviewer`, `researcher`, `viewer` | Append-only review & status transition audit log |
| `POST /api/governance/reviews/{intake_id}` | `admin`, `reviewer` | Submit review decision (`under_review`, `approved`, `rejected`, `revision_required`) with optimistic `revision` concurrency and self-approval prevention |
| `POST /api/governance/withdraw/{intake_id}` | `admin`, `reviewer`, `researcher` (own) | Withdraw contribution, exclude from training, invalidate affected snapshots, flag model lineage |
| `GET /api/governance/snapshots` | `admin`, `reviewer`, `researcher`, `viewer` | List immutable dataset snapshots |
| `POST /api/governance/snapshots` | `admin`, `reviewer` | Create immutable versioned snapshot with `manifest_sha256` |
| `GET /api/governance/snapshots/compare` | `admin`, `reviewer`, `researcher`, `viewer` | Compare two snapshots (added/removed IDs, split deltas) |
| `GET /api/governance/snapshots/{id}/verify` | `admin`, `reviewer`, `researcher`, `viewer` | Recompute `manifest_sha256` and verify all stored PNGs on disk |
| `GET /api/governance/snapshots/{id}/export` | `admin` | Export privacy-minimized snapshot manifest |

---

## 3. Review Lifecycle & Eligibility Rules

- **Lifecycle states:** `pending_review` → `under_review` / `revision_required` / `approved` / `rejected` / `withdrawn`.
- **Self-approval prevention:** Submitters (`submitted_by.username`) cannot approve their own contributions (`403 Forbidden`).
- **Centralized eligibility engine (`evaluate_training_eligibility`):** Never trusts client flags. An image is `training_eligible: true` only when all 9 checks pass:
  1. Image format/dimensions/size validation passed.
  2. Approved by an independent authorized reviewer.
  3. Valid human reference label (`0` or `1`) and verified standard (`dataset_label`, `pathology`, `radiologist_consensus`).
  4. Complete provenance (`image_sha256`, `pixel_sha256`, `stored_sha256`, `source`, `hospital_id`, `patient_id`).
  5. Belongs to `train` partition (`validation` and `test` are excluded from training).
  6. Not `withdrawn` or `rejected`.
  7. No cross-split patient leakage, no raw/pixel duplicates, and not a public PneumoniaMNIST `val`/`test` holdout image submitted as `train`.
  8. Stored PNG exists on disk and matches `stored_sha256`.
  9. Research-use authorization recorded (`clinical_use: false`).

---

## 4. Known Limitations

- Automatic ML training, federated image updates, and model promotion remain out of scope for Phase 6 (scheduled for Phase 7+).
- Live browser visual verification of the new **Dataset management** tab was not executed in headless Chrome in this session.
