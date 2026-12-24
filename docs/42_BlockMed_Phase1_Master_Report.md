# BlockMed-FL — Project Phase 1 Master Report

**Author:** Rajashri B. Khadke  
**Guide:** Prof. Nilesh Chaudhari, Dept. of CSE  
**Workspace:** `V:\M.Tech Research and Development`  
**Status:** Local research-only prototype (not clinically validated)

---

## 1. Executive Summary & Thesis Contribution

**BlockMed-FL** is a self-healing, blockchain-audited, federated medical AI research platform designed to run on an ordinary workstation (`8–16 GB RAM`, CPU).

### What Makes This Thesis Different
Most existing papers implement only one piece (either robust aggregation *or* blockchain logging *or* a medical image classifier). BlockMed-FL integrates:
1. **Two-layer defense:** `FLTrust`-style pre-merge filtering + validator-verified **autonomous self-healing rollback** (`30/30` local trials, median `56.5 ms` component / `160.2 ms` HTTP).
2. **Governance-first continuous learning:** EXIF scrubbing, SHA-256 + canonical pixel duplicate checks, patient-split leakage prevention, independent human review (no self-approval), explicit research authorization, and immutable dataset snapshots.
3. **Real multi-process federation foundation:** 1 coordinator OS process + 3 independent hospital OS processes (`site-a`, `site-b`, `site-c`) communicating over authenticated loopback HTTP with Windows DPAPI-protected credentials (`5/5` strict recovery trials passed).
4. **Honest explainability & safe abstention:** Real predictions from 2 trained PyTorch CNNs (`PneumoniaMNIST` & `DermaMNIST` 7 sub-classes), explicit *Research Only* labeling, and safe abstention for unavailable or untrained models (e.g., Breast Cancer in Phase 2).

---

## 2. End-to-End Architecture & Data Flow

```mermaid
flowchart LR
    A[User Browser\nhttp://127.0.0.1:8000] --> B[React + Vite UI\nGrouped Sidebar]
    B -->|CSRF + Session Cookie| C[FastAPI Backend\nsrc/server.py]
    C --> D[Auth & RBAC\ndata/auth.sqlite3]
    C --> E[Governance & Registry\ndata/blockmed.sqlite3]
    C --> F[Pneumonia CNN\npneumonia-public-v2]
    C --> G[DermaMNIST 7-Class CNN\nderma-public-v1]
    C --> H[Local Ganache EVM\n127.0.0.1:18545 / Chain 31337]
    C <-->|Authenticated HTTP + DPAPI| I[Hospital Nodes\nsite-a / site-b / site-c]
```

### Complete Pipeline (Start to Finish)
1. **Single-Image Analysis (`Analyze image`):** Upload JPEG/PNG/WebP (≤ 10 MiB) → client-side type/size check → CSRF-protected POST → PyTorch CPU forward pass → real probabilities (+ Grad-CAM on Pneumonia) → expandable **"How this model works"** panel (live metadata only).
2. **Dataset Governance (`Image intake` → `Dataset library` → `Annotation review`):** Validate & EXIF-strip → deduplicate (SHA-256 + pixel hash) → check patient-split leakage → `pending_review` → independent reviewer approval → explicit research authorization → immutable dataset snapshot.
3. **Training & Approval (`Training Center` → `Model Evaluation` → `Model Registry` → `Model Operations`):** Governed CPU training → candidate-vs-active evaluation → registry approval (self-approval blocked) → controlled activation & autonomous rollback.

---

## 3. Datasets & Exact Image Counts

| Dataset | Modality & Size | Classes | Train | Val | Test | Total (Deduplicated) | Source / License |
|---|---|---|---:|---:|---:|---:|---|
| **`PneumoniaMNIST`** | Chest X-Ray (`28×28` grayscale) | 2 (`Normal`, `Pneumonia`) | 3,817 | 524 | 621 | **4,962** | Zenodo official NPZ (research benchmark) |
| **`DermaMNIST`** | Dermatoscopy (`28×28` RGB) | **7** (`akiec`, `bcc`, `bkl`, `df`, `mel`, `nv`, `vasc`) | 7,006 | 1,002 | 2,005 | **10,013** | Zenodo official NPZ (derived from HAM10000, CC BY-NC 4.0) |
| **`Breast Cancer` (Phase 2)** | Histopathology | Planned (`BreakHis` / `Camelyon17-WILDS`) | — | — | — | Planned | Not trained in Phase 1 |

---

## 4. Trained Models & Verified Evaluation Results

### A. Side-by-Side Held-Out Test Summary
| Model | Dataset | Test n | Accuracy | Balanced Acc | Precision | Recall | F1 | AUROC |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`pneumonia-public-v2`** | `PneumoniaMNIST` | 621 | **85.51%** | **82.21%** | **83.52%** | **95.61%** | **89.16%** | **0.9226** |
| **`derma-public-v1`** | `DermaMNIST` (macro) | 2,005 | **73.02%** | **37.24%** | **46.62%** | **37.24%** | **37.73%** | N/A |

### B. Pneumonia Test Confusion Matrix (`n = 621`)
- True Negative (TN): **161** | False Positive (FP): **73**
- False Negative (FN): **17** | True Positive (TP): **370**

### C. DermaMNIST Per-Class Test Metrics (`n = 2,005`)
| Code | Sub-Disease | Support | Precision | Recall | F1 Score |
|---|---|---:|---:|---:|---:|
| `nv` | Melanocytic nevi | 1,341 | 82.43% | 91.65% | **86.79%** |
| `bcc` | Basal cell carcinoma | 103 | 44.04% | 46.60% | 45.28% |
| `bkl` | Benign keratosis-like lesions | 220 | 48.92% | 41.36% | 44.83% |
| `akiec` | Actinic keratoses | 66 | 32.26% | 45.45% | 37.74% |
| `mel` | Melanoma | 223 | 52.03% | 28.70% | 36.99% |
| `vasc` | Vascular lesions | 29 | 66.67% | 6.90% | 12.50% |
| `df` | Dermatofibroma | 23 | 0.00% | 0.00% | 0.00% |

*Weakest classes (`df`, `vasc`, `mel`) reflect severe class imbalance in the 28×28 public dataset.*

---

## 5. Generated Charts, Screenshots & Proof Artifacts

### Evaluation & Training Graphs
- Pneumonia 2×2 Confusion Matrix: `artifacts/evaluation_charts/pneumonia_confusion_matrix.png`
- DermaMNIST 7-Class F1 Chart: `artifacts/evaluation_charts/dermamnist_per_class_f1.png`
- DermaMNIST 12-Epoch Training Curve: `artifacts/evaluation_charts/dermamnist_training_curve.png`
- FL Defense Comparison Plot (synthetic): `experiments/plots/fl_defense_comparison.png`

### Demo & Explainability Images
- Pneumonia Input: `artifacts/browser-qa/public-research-input.png`
- Pneumonia Grad-CAM: `artifacts/browser-qa/public-model-gradcam.png`
- DermaMNIST Samples: `artifacts/demo_images/skin_nv_test_0.png`, `skin_mel_test_2.png`, `skin_bcc_test_10.png`, `skin_akiec_test_3.png`, `skin_bkl_test_9.png`

### Dashboard Screenshots & QA Recording
- `artifacts/browser-qa/desktop-overview.png`, `desktop-research-image-model.png`, `desktop-annotations.png`, `desktop-integrations.png`, `mobile-image-abstention.png`
- Live Chrome QA walkthrough recording: `C:/Users/HP/.gemini/antigravity/brain/2ccad373-c21c-4008-bfd4-e1cea27a2953/recording.mp4`

### Raw Evidence Files
- `artifacts/pneumonia-public-v2/evaluation.json`
- `artifacts/dermamnist-v1/evaluation.json` & `split_audit.json`
- `experiments/reports/self_healing_summary.json`
- `artifacts/verification/federation_recovery_summary.json` & `federation_recovery_trials.csv`
- `docs/41_Phase93_Research_Evaluation.md`

---

## 6. Reliability Benchmarks (Verified Locally)

### Self-Healing Rollback (30 Isolated PyTorch Trials)
- Success rate: **30/30 (100%)**
- Component recovery time: median **56.506 ms** (mean `62.534 ms`, p95 `97.843 ms`)
- Baseline inference: median **7.438 ms** | Post-recovery inference: median **7.763 ms**

### 4-Process Federation Runtime (5 Strict Chronological Trials)
- Environment: 1 coordinator + 3 hospital OS processes on one Windows workstation (loopback HTTP, DPAPI credentials)
- Success rate: **5/5 (100%)**
- Coordinator startup: mean **5.542s** | Enroll 3 nodes: mean **4.021s** | Initial 3/3 online: mean **4.867s**
- Stop Hospital B: mean **2.289s** | Outage detection: mean **8.924s**
- Hospital B fresh recovery: mean **9.988s** | Coordinator restart recovery: mean **5.340s**

---

## 7. How to Start, Verify & Stop Everything

```powershell
# Start full stack (UI + FastAPI + local Ganache + Pneumonia & Derma models)
START_RESEARCH.bat

# Optional: start 3 independent local hospital processes (site-a, site-b, site-c)
START_FEDERATION.bat

# Verify stack health
.\.venv\Scripts\python.exe start.py --research-stack --check

# Run automated tests
.\.venv\Scripts\python.exe -m pytest tests/test_federation_nodes.py tests/test_federation_health_monitor.py tests/test_federation_credentials.py tests/test_auth.py tests/test_unified_analyze_api.py -q
node --test frontend/tests/*.test.js
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build

# Regenerate Phase 9.3 evaluation report & charts
.\.venv\Scripts\python.exe experiments/generate_phase93_report.py

# Stop cleanly
STOP_RESEARCH.bat
STOP_FEDERATION.bat
```

- **Dashboard URL:** `http://127.0.0.1:8000`
- **Local Ganache RPC:** `http://127.0.0.1:18545` (chain ID `31337`, contract `0xe78A0F7E598Cc8b0Bb87894B0F60dD2a88d6a8Ab`, chain data in `blockchain/chain-data/`)
- **Databases:** `data/auth.sqlite3` (users/roles/sessions) and `data/blockmed.sqlite3` (intake, governance, training, registry, activation, federation)

---

## 8. Security, Governance & Roles
- Local session auth with password hashing, CSRF token enforcement on state-changing requests, and 4 server-side roles: `admin`, `reviewer`, `researcher`, `viewer`.
- Hospital federation nodes use separate Windows DPAPI-protected machine credentials supporting `rotate`, `revoke`, and `restore`.
- Zero raw medical images are stored on the blockchain — only round hashes and verification metadata.

---

## 9. Judge Q&A Cheat Sheet
1. **Is the blockchain real?** Yes — a real local EVM (`Ganache`, chain ID `31337`), not a public mainnet/testnet.
2. **Are both models real ML?** Yes — PyTorch CNNs trained on `PneumoniaMNIST` and `DermaMNIST` with real held-out test metrics.
3. **Why isn't training automatic on every upload?** By design, unverified uploads never poison the training set; they require human review, authorization, and an immutable snapshot.
4. **Is this clinically validated?** No — Phase 1 is a research-only, single-workstation prototype on public 28×28 benchmarks.

---

## 10. Honest Limitations & Phase 2 Roadmap
- **Phase 1 Limitations:** 28×28 low-resolution public benchmarks; severe class imbalance in `DermaMNIST` (`df`, `vasc`); single-workstation loopback federation; no clinical validation; Chrome DevTools MCP blocked automated file upload outside workspace roots; React component tests (Vitest + RTL) not installed yet.
- **Phase 2 Roadmap:**
  1. Full-resolution **HAM10000** (`450×600`) with `EfficientNet-B0` / `ResNet-18` + class-weighted loss + Grad-CAM for skin lesions.
  2. **Breast Cancer** model (`BreakHis` / `Camelyon17-WILDS`).
  3. **Phase 8.2+:** Hospital-local medical image intake, local training inside `site-a`/`b`/`c`, encrypted weight exchange, robust aggregation, and multi-validator blockchain recovery.
  4. Multi-machine TLS deployment and full automated browser/component QA.
