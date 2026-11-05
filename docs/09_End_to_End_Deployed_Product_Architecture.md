# DOCUMENT 9: End-to-End Deployed Product Architecture

**Project Title:** *A Self-Healing Blockchain-Orchestrated Federated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology*  
**Document Purpose:** Complete System Topology, Interconnected Component Interfaces, and Live Operational Lifecycle  

---

## 1. What the Final Fully Working Product Looks Like

When your M.Tech project is completed, demonstrated to your examiner, and packaged for deployment, it is not just a loose collection of Python scripts. It is an **integrated, enterprise-grade multi-hospital oncology federated learning network** consisting of five interconnected subsystems:

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                 THE FINAL DEPLOYED PRODUCT TOPOLOGY                                     │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                         │
│  [HOSPITAL CLIENTS]        [CONSORTIUM GATEWAY]       [DECENTRALIZED STORAGE]     [BLOCKCHAIN CORE]     │
│  5 Edge Node Daemons       Aggregation & Trust Engine IPFS Content-Addressed     Hardhat / Local EVM    │
│  ┌──────────────────┐      ┌────────────────────┐     ┌─────────────────────┐    ┌────────────────────┐ │
│  │ Hospital Node H1 │◄────►│ FLTrust Coordinator│────►│ Model Checkpoints   │    │ ModelRegistry.sol  │ │
│  │ BreakHis Local D1│      │ • Cosine Scoring   │     │ • CID: QmXoy...     │    │ • State Hashes     │ │
│  ├──────────────────┤      │ • Mag Normalization│     │ • Canonical Weights │    │ • Byzantine Median │ │
│  │ Hospital Node H2 │◄────►│ • Deterministic    │     └──────────┬──────────┘    │ • EMA Rollback Rule│ │
│  │ BreakHis Local D2│      │   Byte Serializer  │                │               │ • Slashing Engine  │ │
│  ├──────────────────┤      └─────────┬──────────┘                │               └─────────▲──────────┘ │
│  │ Byzantine Node H3│                │                           │                         │            │
│  │ (Adaptive Poison)│                ▼ Candidate W_t             ▼ Download & Verify Hash  │ Web3.py    │
│  ├──────────────────┤      ┌────────────────────────────────────────┐                      │ Bridge     │
│  │ Hospital Node H4 │      │ Multi-Validator Committee (V1, V2, V3) │                      │            │
│  │ BreakHis Local D4│      │ • Evaluates W_t on held-out test sets  │──────────────────────┘            │
│  ├──────────────────┤      │ • Signs cryptographic score receipts   │                                   │
│  │ Hospital Node H5 │      └────────────────────────────────────────┘                                   │
│  │ BreakHis Local D5│                                                                                   │
│  └──────────────────┘                                                                                   │
│           ▲                                                                                             │
│           └─────────────────────── WebSockets / REST API ───────────────────────┐                       │
│                                                                                 ▼                       │
│                                                     ┌─────────────────────────────────────────────────┐ │
│                                                     │ LIVE ONCOLOGY FEDERATED MONITORING DASHBOARD    │ │
│                                                     │ • Real-time Round Progress & Loss Curves        │ │
│                                                     │ • Hospital Trust Scores & Cosine Radar Chart    │ │
│                                                     │ • On-Chain Transaction & Gas Usage Feed         │ │
│                                                     │ • Visual "ROLLBACK FIRED & NODE SLASHED" Alert  │ │
│                                                     └─────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Interconnected Component Specifications & Dataflow

Every subsystem communicates via strict, standardized interfaces. Below is the exact data contract between all five components:

---

### Component 1: Hospital Edge Daemon (`src/client.py`)
Each hospital runs a lightweight Python background worker.
* **Input:** Receives current verified global model weights $W^{(t-1)}$ from storage.
* **Operation:** 
  1. Verifies SHA-256 hash of downloaded weights against the blockchain `lastFinalizedHash`.
  2. Executes $E = 2$ local epochs of AdamW / SGD on local private histology scans $\mathcal{D}_k$.
  3. Computes parameter update: $g_k^{(t)} = w_k^{(t)} - W^{(t-1)}$.
* **Output:** Encodes $g_k^{(t)}$ and transmits payload to Aggregation Gateway:
  ```json
  {
    "round": 12,
    "client_id": "hospital_02",
    "client_address": "0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
    "num_samples": 450,
    "gradient_vector_b64": "<base64_encoded_float32_tensor>",
    "signature": "0x3a1b...ecdsa_signature"
  }
  ```

---

### Component 2: Aggregation & Trust Coordinator (`src/coordinator.py`)
The coordinator orchestrates the round computation without ever accessing private patient scans.
* **Step 1 (Root Inference):** Computes $g_0^{(t)}$ on the small, clean public reference dataset $\mathcal{D}_0$.
* **Step 2 (Trust Scoring):** Computes cosine similarity $TS_k = \max(0, \cos(g_k, g_0))$ and normalizes gradient norms.
* **Step 3 (Aggregation):** Computes candidate global model: $W^{(t)} = W^{(t-1)} + \eta \sum TS_k \tilde{g}_k$.
* **Step 4 (Canonical Serialization):** Flattens weights into deterministic little-endian IEEE 754 byte string and generates the 32-byte cryptographic digest $H^{(t)} = \text{SHA-256}(\text{Bytes})$.
* **Step 5 (Off-Chain Storage):** Writes weights to disk/IPFS, producing storage URI `ipfs://QmXoyp...`.
* **Step 6 (Candidate Registration):** Transacts with smart contract to register the candidate round:
  ```solidity
  contract.registerCandidate(round=12, stateHash=0x9f8b..., ipfsCID="QmXoyp...", contributors=[0x709..., 0x3C4...])
  ```

---

### Component 3: Off-Chain Storage Plane (`src/storage.py`)
Model parameters (46.8 MB for ResNet-18) are stored off-chain using Content-Addressed Storage:
* **Local Mode:** Stored in directory `data/checkpoints/checkpoint_round_{t}_{hash[:8]}.pt`.
* **Decentralized Mode:** Pinned to an IPFS daemon (or local mock IPFS cluster).
* **Guaranteed Integrity:** A hospital never loads a file based solely on its filename. It reads the raw file bytes, computes `hashlib.sha256(file_bytes).hexdigest()`, and compares it to the on-chain recorded hash. If even one byte differs, the file is rejected immediately.

---

### Component 4: Multi-Validator Committee (`src/validator.py`)
Three rotating hospitals ($V_1, V_2, V_3$) serve as auditors for the round.
* **Download & Verify:** Fetch candidate $W^{(t)}$ using the IPFS CID; verify `SHA-256(weights) == candidateHash`.
* **Inference:** Run forward-pass validation across their held-out local validation datasets (containing both benign and malignant tumor histology slides).
* **Clinical Metric:** Calculate Macro F1 and Clinical Sensitivity ($0.0000$ to $1.0000$).
* **On-Chain Submission:** Scale metric by $10^4$ (integer basis points, e.g., $88.45\% \rightarrow 8845$) and invoke smart contract:
  ```solidity
  contract.submitValidationScore(round=12, score=8845)
  ```

---

### Component 5: Blockchain Smart Contract State Machine (`blockchain/contracts/ModelRegistry.sol`)
The Solidity contract deployed on local Hardhat EVM functions as the supreme consensus engine.
* **State 1 (`CANDIDATE`):** Awaiting validator scores.
* **State 2 (`CONSENSUS_EVAL`):** Extracts median of validator scores:
  $$S^{(t)} = \text{Median}(S_1, S_2, S_3)$$
* **State 3 (`ACCEPT` or `ROLLBACK`):**
  - If $S^{(t)} \ge \mu_{\text{EMA}} - \delta$: Round is marked `FINALIZED`. Client rewards logged.
  - If $S^{(t)} < \mu_{\text{EMA}} - \delta$ for $k$ consecutive rounds: **Autonomous Rollback Triggered**.
    1. Contract rewinds `currentRound` to $t - k$.
    2. Emits on-chain event `RollbackTriggered(fromRound=t, toRound=t-k, restoredHash=H_{t-k})`.
    3. Executes slashing: resets security deposits of all hospitals that contributed updates during rounds $t-k+1 \dots t$ to 0.

---

### Component 6: Real-Time Web Monitoring Dashboard (`src/dashboard/`)
A live visual dashboard gives examiners, guides, and hospital administrators 100% transparency into the federated process.
* **Technology:** Lightweight FastAPI backend serving a responsive Vanilla CSS/JS glassmorphic dashboard.
* **Visual Components:**
  1. *Global Performance Chart:* Live plot of Sensitivity & AUC over rounds, showing the sudden dip during an attack and the immediate recovery upon rollback.
  2. *Hospital Trust Radar:* Visual representation of cosine similarity scores, highlighting Byzantine nodes in red and honest nodes in green.
  3. *Blockchain Transaction Ledger:* Live stream of on-chain transactions, gas used, candidate commits, and slashing alerts.
  4. *Rollback Event Modal:* When an anomaly is detected, a prominent visual alert appears: **"MALICIOUS POISON DETECTED: SMART CONTRACT REVERTED STATE TO ROUND 10. OFFENDING CLIENTS SLASHED."**

---

## 3. End-to-End Operational Lifecycle: Step-by-Step Sequence

```
TIME ──►
Round t-1 (Healthy):
  [Clients Train] ──> [FLTrust Filters] ──> [Candidate Model Saved] ──> [Validators Score: 89.1%]
  ──> [Smart Contract Finalizes Round t-1] ──> Checkpoint H_(t-1) Anchored On-Chain.

Round t (Adaptive Attack Injected):
  1. Rogue Hospital H3 crafts stealth poison with cos(g3, g0) = 0.12 (bypasses FLTrust).
  2. Candidate model W_t generated and saved; State Hash H_t committed to Blockchain.
  3. Validators V1, V2, V3 evaluate W_t on private oncology test sets.
  4. Sensitivity drops to 85.5% (below EMA expectation).
  5. Contract records Anomaly Count C = 1 (Warning status; waiting for round t+1).

Round t+1 (Second Attack Round):
  1. Poison accumulates. Candidate W_(t+1) produced; Hash H_(t+1) committed.
  2. Validators evaluate W_(t+1); Sensitivity drops further to 82.0%.
  3. Anomaly Count increments: C = 2 >= k (Threshold reached!).
  4. SMART CONTRACT AUTONOMOUSLY EXECUTES _executeRollback():
     • Marks rounds t and t+1 as ROLLED_BACK.
     • Slashes H3's security stake to 0; blacklists H3's address.
     • Emits RollbackTriggered(from=t+1, to=t-1, restoredHash=H_(t-1)).
  5. Honest hospitals H1, H2, H4, H5 receive WebSocket event.
  6. Edge nodes download weights for H_(t-1), verify SHA-256 matches, and resume training.
  7. Global sensitivity is restored to 89.1%. Attack neutralized.
```

---

## 4. Final System Deliverable Checklist

When ready for submission, your project will feature:
1. `src/` — Clean, documented PyTorch federated learning engine.
2. `blockchain/` — Solidity contract with automated unit tests running on local Hardhat.
3. `data/` — BreakHis oncology dataset partitioned into non-IID hospital splits.
4. `experiments/` — Automated scripts reproducing all benchmark tables and plots.
5. `dashboard/` — Live interactive web interface for your viva demonstration.
6. `docs/` — Complete 12-document academic and engineering thesis documentation.

---

## 5. Clinical Deployment & Medical Student Educational Copilot

Once the global model reaches certified convergence, the framework exposes an ultra-low latency (<100ms) **Diagnostic & Educational Inference Microservice**:

```
[ Hospital Client Browser / Digital Microscope ]
                     │
                     ▼ (Encrypted Local DICOM / WSI Tile)
       ┌───────────────────────────────┐
       │   FastAPI Inference Gateway   │
       └──────────────┬────────────────┘
                      │
        ┌─────────────┴─────────────┐
        ▼                           ▼
┌────────────────────────┐  ┌────────────────────────────────────┐
│ Senior Doctor Mode     │  │ Medical Student & Resident Mode    │
├────────────────────────┤  ├────────────────────────────────────┤
│ • Biopsy triage        │  │ • Interactive case evaluation      │
│ • Tumor margin heatmap │  │ • Comparison with consensus AI     │
│ • Second opinion score │  │ • Rare cancer morphology study     │
└────────────────────────┘  └────────────────────────────────────┘
```

1. **Explainable AI with Grad-CAM:** Generates visual saliency overlays directly on histopathology slides, showing exactly which cellular nuclei and mitotic figures triggered the malignancy score.
2. **Accelerated Residency Learning:** Medical students interact with real clinical cases aggregated from thousands of hospitals, experiencing in 2 years of pathology residency what traditionally required 10–15 years of clinical exposure.
3. **Continuous Lifelong Refinement:** As participating hospitals process 10 new scans daily, the global model dynamically absorbs new cancer variations, ensuring doctors and students always consult the world's most up-to-date diagnostic consensus.

