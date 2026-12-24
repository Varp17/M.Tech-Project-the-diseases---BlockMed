# BlockMed-FL — New Laptop Setup Guide

Give this file to Antigravity (or follow it manually) on the new Windows laptop after copying the project folder.

---

## 0. Install Python, Node.js & Ganache from Scratch (Fresh Windows Laptop)
If the new laptop has **no Python, no Node.js, and no Ganache**, run these first in PowerShell (then close & reopen PowerShell so `PATH` refreshes):

```powershell
# Install Python 3.11 and Node.js 20 LTS via winget
winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements

# Verify after reopening PowerShell
python --version
node -v
npm -v
```

*(**Ganache** does NOT need a global install — running `npm --prefix blockchain install` in Step 2 installs `ganache` locally into `blockchain/node_modules/`, and `START_RESEARCH.bat` launches it automatically on `127.0.0.1:18545`.)*

---

## 1. What to Copy from the Old Laptop
Copy the full `M.Tech Research and Development` folder, **skipping**:
- `.venv/`
- `frontend/node_modules/`
- `blockchain/node_modules/`

**Keep:** `artifacts/`, `data/`, `blockchain/chain-data/`, `src/`, `frontend/src/`, `frontend/public/`, `experiments/`, `docs/`, `tests/`, `*.bat`, `start.py`, `requirements.txt`.

---

## 1B. Everything Lives Inside This Project Folder (No Scattered App Data)
BlockMed-FL is already structured so all runtime data stays inside the copied project folder:
- `data/auth.sqlite3` — accounts, roles, designations, sessions
- `data/blockmed.sqlite3` — intake images, reviews, authorizations, snapshots, model registry
- `data/federation/` — coordinator DB + `site-a`, `site-b`, `site-c` local storage
- `artifacts/` — trained PyTorch models, charts, demo images, PDFs
- `blockchain/chain-data/` — local Ganache blockchain state
- `.venv/`, `frontend/node_modules/`, `blockchain/node_modules/` — all dependencies inside the folder

---

## 2. Install Dependencies (One-Time on New Laptop)
Prerequisites: **Python 3.11+**, **Node.js 20+**.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix frontend install
npm --prefix blockchain install
```

*(Note: If `pip` reports a stale `SSL_CERT_FILE` / PostgreSQL cert path, run `Remove-Item Env:SSL_CERT_FILE, Env:REQUESTS_CA_BUNDLE -ErrorAction SilentlyContinue` in that PowerShell window first.)*

---

## 3. Fix `pneumonia-public-v2` Path (Only if Drive Letter Changed)
If the project folder is no longer on `V:\M.Tech Research and Development`, update the `artifact_dir` path in `data/blockmed.sqlite3` (`model_registry_versions`) to point to `<NEW_PROJECT_PATH>\artifacts\pneumonia-public-v2`.

---

## 4. Start the Stack
```powershell
START_RESEARCH.bat
```
- Builds `frontend/dist`
- Starts local Ganache on `127.0.0.1:18545` (`chain ID 31337`)
- Starts FastAPI backend + both PyTorch models on `http://127.0.0.1:8000`

---

## 5. Re-Enroll the 3 Local Hospital Nodes (Required for New Windows DPAPI Account)
Start the 3 independent hospital processes:
```powershell
START_FEDERATION.bat
```
Then enroll, approve, and send an initial heartbeat for all 3 nodes:
```powershell
.\.venv\Scripts\python.exe -c "
from src.federation.node_registry import FederationNodeRegistry
from src.federation.schemas import NodeRegisterInput, NodeHeartbeatInput, ResourceSnapshot

reg = FederationNodeRegistry('data/federation/coordinator/federation.db')
for node_id, name, port in [
    ('research-site-a', 'Hospital A (Pune Research)', 8101),
    ('research-site-b', 'Hospital B (Mumbai Research)', 8102),
    ('research-site-c', 'Hospital C (Nagpur Research)', 8103),
]:
    inv = reg.create_invitation(node_id, actor='varunpatil0217', ttl_seconds=900)
    res = reg.register_node(
        NodeRegisterInput(
            node_id=node_id,
            site_name=name,
            host='127.0.0.1',
            port=port,
            supported_tasks=['pneumonia', 'dermatoscopy'],
            resources=ResourceSnapshot(device='cpu'),
        ),
        enrollment_token=inv['enrollment_token'],
        require_invitation=True,
    )
    reg.approve_node(node_id, actor='varunpatil0217', reason='New laptop enrollment')
    reg.record_heartbeat(
        node_id,
        NodeHeartbeatInput(status='ONLINE', resources=ResourceSnapshot(device='cpu')),
        token=res['node_token'],
    )
    print(node_id, 'enrolled & approved')
"
```

---

## 6. Quick Verify
- Open **http://127.0.0.1:8000** and sign in (`varunpatil0217` — same password from `data/auth.sqlite3`).
- Check **Workspace → Trained Data & Charts** (real charts & sample images).
- Check **Workspace → Analyze image** (both **Pneumonia** & **Skin Lesion** models live).
- Check **Federation & Lab → Federation Center** (all 3 hospitals visible).
- Stop cleanly later with `STOP_RESEARCH.bat` and `STOP_FEDERATION.bat`.
