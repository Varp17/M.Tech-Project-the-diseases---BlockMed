# BlockMed-FL — Viva Q&A & Step-by-Step Setup Guide (Phase 1)

**Author:** Rajashri B. Khadke  
**Guide:** Prof. Nilesh Chaudhari, Dept. of CSE  
**Workspace:** `V:\M.Tech Research and Development`

---

## Part 1 — Step-by-Step Live Demo Setup

1. **Start the full stack:**
   ```powershell
   START_RESEARCH.bat
   ```
   *(Builds the React frontend, starts local Ganache on `127.0.0.1:18545`, starts FastAPI on `127.0.0.1:8000`, and loads both PyTorch models.)*

2. **Optional — start the 3 local hospital nodes:**
   ```powershell
   START_FEDERATION.bat
   ```

3. **Open the dashboard:**
   - URL: `http://127.0.0.1:8000`
   - Login: `varunpatil0217` / `BlockMed@2026!Admin` *(role: `admin`)*

4. **Walkthrough order for judges (3 minutes):**
   1. **System health** — Show Backend `UP`, local Ganache `Connected` (chain ID `31337`), and active model status.
   2. **Analyze image** — Upload a **Skin Lesion** PNG (`artifacts/demo_images/skin_nv_test_0.png`) to show 7 sub-class probabilities and **"How this model works"**. Switch to **Pneumonia** (`artifacts/browser-qa/public-research-input.png`). Switch to **Breast Cancer** to show the safe Phase 2 guard.
   3. **Image intake → Dataset library** — Explain EXIF scrub, duplicate/leakage checks, human review, and immutable snapshots.
   4. **Training Center → Model Evaluation → Model Registry → Model Operations** — Explain governed batch training and autonomous rollback (`30/30`, median `56.5 ms`).
   5. **Federation Center** — Show live topology, coordinator & monitoring worker status, and DPAPI credential controls.

5. **Stop cleanly after the demo:**
   ```powershell
   STOP_RESEARCH.bat
   STOP_FEDERATION.bat
   ```

---

## Part 2 — Quick Verification Commands

| Purpose | Command |
|---|---|
| Verify stack health | `.\.venv\Scripts\python.exe start.py --research-stack --check` |
| Backend regression (`31 passed`) | `.\.venv\Scripts\python.exe -m pytest tests/test_unified_analyze_api.py tests/test_auth.py tests/test_federation_nodes.py tests/test_federation_health_monitor.py tests/test_federation_credentials.py -q` |
| Frontend unit tests (`21/21`) | `node --test frontend/tests/*.test.js` |
| Frontend lint (`0 warnings/errors`) | `npm.cmd --prefix frontend run lint` |
| Production build | `npm.cmd --prefix frontend run build` |
| Check health APIs | `GET /api/health`, `GET /api/derma-model/status`, `GET /api/blockchain/status` |

---

## Part 3 — Viva-Ready Explanations & Judge Q&A

### 1. How It Analyzes an Image (Step-by-Step)
- Open **Analyze image**, select **Pneumonia** or **Skin Lesion**, and upload a JPEG/PNG/WebP (≤ 10 MiB).
- Browser validates file type + size and sends a CSRF-protected request to FastAPI.
- Backend runs the real PyTorch CNN (`pneumonia-public-v2` or `derma-public-v1`) on CPU.
- Returns real probabilities (+ Grad-CAM on Pneumonia) and live metadata in **"How this model works"**.

### 2. How Training Works (and Protects Accuracy)
- Inference uploads **never** enter training automatically.
- Pipeline: **Image intake** (EXIF scrub + duplicate/leakage check) → **Independent human review** (no self-approval) → **Explicit research authorization** → **Immutable snapshot** → **Training Center** → **Evaluation** (candidate vs active) → **Model Registry** approval.

### 3. Is the Blockchain Working?
- **Yes, locally:** `Ganache` (`127.0.0.1:18545`, chain ID `31337`, contract `0xe78A0F7E598Cc8b0Bb87894B0F60dD2a88d6a8Ab`, data in `blockchain/chain-data/`).
- Stores only lightweight round hashes and verification state — never raw patient images.
- *(Honest note: local development chain, not public mainnet/testnet.)*

### 4. What Is Real-Time vs Batch?
- **Real-time:** SQLite databases (`data/auth.sqlite3`, `data/blockmed.sqlite3`), CPU image inference, 5s Federation Center polling, System health telemetry.
- **Batch by design:** Model retraining (via Training Center / scheduler after human review).
- **Phase 2:** Multi-hospital federated image training across `site-a`/`b`/`c` (`Phase 8.2+`).

### 5. Actual Phase 1 Metrics
- **Pneumonia (`PneumoniaMNIST`, `n = 621` test):** Accuracy **85.51%**, Recall **95.61%**, F1 **89.16%**, AUROC **0.9226**.
- **Skin Lesion (`DermaMNIST`, 7 sub-classes, `n = 2,005` test):** Accuracy **73.02%**, Macro F1 **37.73%** (weakest minority classes: `df`, `vasc`).
- **Self-healing rollback (30 local trials):** **30/30 (100%)**, median **56.5 ms** component / **160.2 ms** HTTP.
- **4-process federation recovery (5 strict trials):** **5/5 (100%)**, outage detection mean **8.92s**, Hospital B recovery mean **9.99s**, coordinator restart recovery mean **5.34s**.

### 6. One-Line Thesis Summary for Judges
> *"We built a reproducible, laptop-runnable, self-healing medical AI platform that keeps raw patient data local, prevents unverified uploads or poisoned updates from breaking the model, recovers automatically in ~57 ms when a model fails, and audits every round on a local blockchain."*

### 7. Next Phases (Project Phase 2)
1. Full-resolution **HAM10000** (`450×600`) + `EfficientNet-B0` / `ResNet-18` with class-weighted loss.
2. **Breast Cancer** model (`BreakHis` / `Camelyon17-WILDS`).
3. **Phase 8.2+:** Hospital-local image intake, federated weight exchange, `FLTrust` aggregation, and multi-validator blockchain recovery.
4. Multi-machine TLS deployment and full automated browser/component QA.
