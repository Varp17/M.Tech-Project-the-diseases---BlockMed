# BlockMed-FL — Project Phase 2 Architecture, Real-World Use Cases & Execution Plan

**Date:** 25 December 2026  
**Scope:** Planning & design specification for Project Phase 2 (research-only prototype; no clinical deployment claimed).

---

## 1. Real-World Use Cases Phase 2 Solves

1. **Multi-Hospital Collaboration Without Sharing Raw Images**
   - *Scenario:* Hospital A (Pune), Hospital B (Mumbai), and Hospital C (Nagpur) want a stronger skin-lesion or chest X-ray model without sending patient images to a central server.
   - *Solution:* Raw images stay encrypted inside each hospital's own storage; only verified model updates and cryptographic hashes leave the site.

2. **Verified Hospital Onboarding & Accountability**
   - *Scenario:* A new diagnostic center requests to join the federation.
   - *Solution:* Admin registers its **name, location, endpoint URL, contact username, and phone number**, issues a time-limited invitation, verifies its machine credentials, and records explicit approval.

3. **Role & Designation-Based Clinical Governance**
   - *Scenario:* A lab technician uploads an image, a dermatologist/radiologist reviews it, and a department admin approves it for training.
   - *Solution:* Every user carries a **RBAC role** (`viewer`, `researcher`, `reviewer`, `admin`) plus a **designation** (e.g., *Consultant Dermatologist*, *Radiologist*, *Lab Technician*) and contact number. Self-approval stays blocked server-side.

4. **Dedicated Request / Review / Approval Queues**
   - *Scenario:* Reviewers should not hunt across multiple tabs to see what needs action.
   - *Solution:* One clean queue shows **Pending Review → Reviewed → Approved / Rejected**, with filters by disease, hospital, and status, plus full audit history.

5. **Tamper-Evident One-Time Blockchain Audit**
   - *Scenario:* An auditor asks *"Who approved dataset snapshot #12 and when?"*
   - *Solution:* Each finalized action (submission, review, approval) writes a **one-time SHA-256 hash + non-identifying record ID + actor role/timestamp** on-chain. No patient names, no image pixels, and no duplicate writes.

6. **Confidential Hospital-Private Patient Storage**
   - *Scenario:* Patient images and metadata must never be visible to other hospitals or on the blockchain.
   - *Solution:* Off-chain encrypted storage inside the owning hospital (key-protected at rest), accessible only to authorized users at that hospital; blockchain holds only the integrity proof.

---

## 2. Target Architecture (Off-Chain Privacy + On-Chain Proof)

```text
[Hospital User Browser]
        │  HTTPS / CSRF / Session + Role + Designation
        ▼
[Hospital Node (site-a / site-b / site-c)]
  ├─ Encrypted Local Storage (raw images + patient metadata, AES-256-GCM / DPAPI-wrapped key)
  ├─ Local SQLite DB (profiles, review queue, audit outbox)
  └─ Local PyTorch Inference / Training (CPU or GPU)
        │
        │  Only SHA-256 hashes, record IDs, model weight deltas (NO raw images)
        ▼
[Coordinator + Local Blockchain (Ganache / EVM)]
  ├─ Hospital Registry (name, place, URL, contact, DPAPI-bound node credential)
  ├─ One-Time Audit Contract (submission_hash, review_hash, approval_hash, timestamp)
  └─ Model Registry & Self-Healing Rollback Manager
```

---

## 3. Execution Slices (Smallest Complete Milestones)

| Slice | Name | Backend / DB | Frontend | Verification |
|---|---|---|---|---|
| **2.1** | **Rich Hospital Profiles** | Extend `federation_nodes` with `display_name`, `location`, `endpoint_url`, `contact_name`, `contact_phone` | Upgrade `Add Hospital` modal + `HospitalCard` / `HospitalDetails` | Unit tests + enrollment flow test |
| **2.2** | **User Designations & Directory** | Extend `users` in `data/auth.sqlite3` with `full_name`, `designation`, `phone`, `hospital_id` | Update `Manage accounts` + user profile header | Auth/RBAC pytest + form validation |
| **2.3** | **Review & Approval Queue** | Unified `GET /api/requests` + status filters (`pending_review`, `reviewed`, `approved`, `rejected`) | Dedicated **Requests & Approvals** page with slide-over detail & self-approval block | API + role-restriction tests |
| **2.4** | **One-Time On-Chain Audit** | Add idempotent `record_audit_once(event_id, payload_hash)` helper + Solidity event | Show `On-chain tx hash` & `Verified` badge on each approved request | Hardhat/Ganache contract test + duplicate-write rejection test |
| **2.5** | **Encrypted Hospital-Private Storage** | Envelope encryption (AES-256-GCM per hospital, key protected locally) for intake images & metadata | Lock/unlock indicator + hospital-scoped access error for cross-hospital requests | Cross-hospital access denial (403) + decrypt-integrity test |
| **2.6** | **High-Res Models & True FL (Phase 8.2+)** | Full HAM10000 (`450×600`, `EfficientNet-B0`/`ResNet-18`), Breast Cancer (`BreakHis`), hospital-local training & `FLTrust` aggregation | Live federated round progress & per-hospital contribution view | Held-out evaluation report + multi-process FL trial |

---

## 4. Security & Edge-Case Rules (Non-Negotiable)

- **Zero raw patient data on-chain:** Reject any payload containing image bytes, filenames with identifiers, or patient names before hashing.
- **No silent duplicates:** One-time audit events use a unique `event_id` index in SQLite and an on-chain `mapping(bytes32 => bool) recorded` guard.
- **Hospital isolation (anti-IDOR):** Every image/request fetch enforces `request.hospital_id == user.hospital_id` (unless explicit read-only federation admin metadata view).
- **Backward compatibility:** All DB migrations add nullable columns with safe defaults so existing Phase 1 data continues working untouched.
- **Self-approval remains blocked:** Submitter cannot review or approve their own submission, enforced server-side.

---

## 5. Recommended Next Step

Start with **Slice 2.1 (Rich Hospital Profiles)** + **Slice 2.2 (User Designations)** together — they are low-risk additive SQLite/API/UI changes and immediately make the `Add Hospital` and `Manage accounts` screens feel like a real multi-hospital platform.
