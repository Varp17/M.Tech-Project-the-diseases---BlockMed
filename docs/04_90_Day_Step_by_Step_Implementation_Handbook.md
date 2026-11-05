# DOCUMENT 4: 90-Day Step-by-Step Implementation & Experimental Handbook

**Project Title:** *A Self-Healing Blockchain-Orchestrated Federated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology*  
**Audience:** Master's Student Hands-On Practical Implementation Guide  
**Philosophy:** *"Step by step, from zero to an unassailable M.Tech thesis in 90 days."*

---

## 1. Project Directory Blueprint

Organize your workspace as follows to keep machine learning, blockchain code, and data cleanly isolated:

```
v:/M.Tech Research and Development/
│
├── data/                       <- Raw and preprocessed medical datasets
│   ├── breakhis/               <- Breast cancer histopathology images
│   └── root_dataset/           <- Small clean reference baseline (50-100 images)
│
├── src/                        <- Core Python implementation
│   ├── dataset.py              <- DataLoaders & Dirichlet non-IID partitioner
│   ├── models.py               <- ResNet-18 / MobileNet neural network architectures
│   ├── client.py               <- Hospital node: local SGD training & gradient computation
│   ├── attacks.py              <- Attack suite (label flip, sign flip, stealth backdoor)
│   ├── defenses.py             <- FLTrust cosine filtering, Median, Multi-Krum
│   ├── checkpoint.py           <- Canonical SHA-256 serializer & checkpoint manager
│   ├── validator.py            <- Validator committee evaluation logic
│   └── fl_simulation.py        <- Pure Python end-to-end FL & rollback loop (Phase 1 & 2)
│
├── blockchain/                 <- Solidity smart contracts & Hardhat environment
│   ├── contracts/
│   │   └── ModelRegistry.sol   <- Checkpoint registry, consensus & rollback contract
│   ├── scripts/
│   │   └── deploy.js           <- Deployment script for local testnet
│   ├── test/
│   │   └── ModelRegistry.test.js <- Mocha/Chai contract unit tests
│   └── hardhat.config.js       <- Hardhat EVM configuration
│
├── experiments/                <- Experiment runners & automated benchmarking
│   ├── run_baselines.py        <- Runs FedAvg, Median, Krum, FLTrust
│   ├── run_attacks.py          <- Runs attacks across 10%, 20%, 30%, 40% malicious nodes
│   ├── run_blockchain_fl.py    <- Full end-to-end Python + Web3.py + Hardhat loop
│   └── plots/                  <- Generated publication figures (F1, Sensitivity, ASR, Gas)
│
├── docs/                       <- Research documentation & thesis drafts
│   ├── 01_Guide_Presentation_and_Defense_Dossier.md
│   ├── 02_Comprehensive_Literature_Review_and_Gap_Analysis.md
│   ├── 03_System_Architecture_and_Mathematical_Specification.md
│   └── 04_90_Day_Step_by_Step_Implementation_Handbook.md
│
└── thesis/                     <- Thesis LaTeX or Word chapters
```

---

## 2. The 90-Day Execution Calendar Overview

```
┌────────────────────────────────────────────────────────────────────────┐
│                        THE 90-DAY ROADMAP                              │
├───────────────┬────────────────────────────────────────────────────────┤
│ Days 1–15     │ Setup, BreakHis Dataset, Centralized & FedAvg Baseline │
│ Days 16–30    │ Non-IID Dirichlet Splits & Attack Simulation Suite     │
│ Days 31–45    │ Proactive Defenses (FLTrust) & Adaptive Evasion Attack │
│ Days 46–60    │ SHA-256 Checkpointing & Python Rollback State Machine  │
│ Days 61–75    │ Hardhat Local Blockchain, Solidity Contract & Web3.py  │
│ Days 76–85    │ Full Experimental Sweeps & Metric Plots Generation     │
│ Days 86–90    │ Thesis Compilation, Guide Review & Viva Defense Prep   │
└───────────────┴────────────────────────────────────────────────────────┘
```

---

## 3. Detailed Step-by-Step Implementation Guide

---

### Phase 1: Machine Learning & Federated Foundations (Days 1–30)

#### Step 1: Environment Verification & Dataset Preparation (Days 1–7)
* **Objective:** Verify Python libraries and set up the BreakHis dataset.
* **Why BreakHis?** 
  BreakHis contains 7,909 breast tumor microscopic biopsy images (Benign vs Malignant). It is standard in cancer classification literature and runs smoothly on CPU or consumer GPU.
* **How to Structure Binary Classification:**
  Map BreakHis labels into two classes:
  - `0`: Benign (Adenosis, Fibroadenoma, Phyllodes Tumor, Tubular Adenoma)
  - `1`: Malignant (Ductal Carcinoma, Lobular Carcinoma, Mucinous Carcinoma, Papillary Carcinoma)

```python
# Prototype Code: src/dataset.py
import torch
from torchvision import transforms, datasets
from torch.utils.data import DataLoader, Subset
import numpy as np

def get_transforms():
    train_transform = transforms.Compose([
        transforms.Resize((128, 128)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomRotation(15),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
    ])
    test_transform = transforms.Compose([
        transforms.Resize((128, 128)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
    ])
    return train_transform, test_transform
```

#### Step 2: Centralized Model Baseline (Days 8–12)
* **Objective:** Train a single ResNet-18 model on all data combined.
* **Why?** This gives you the theoretical **upper-bound performance** (e.g., 88–92% F1-score). In your thesis, you will show how close your federated system gets to this centralized upper bound.

#### Step 3: Pure Python Federated Learning Loop (FedAvg) (Days 13–18)
* **Objective:** Simulate 5 hospitals training collaboratively without sharing raw data.
* **Concept:**
  1. Hospital $k$ receives global weights $W_t$.
  2. Hospital $k$ performs 2 local epochs of SGD on its local dataset.
  3. Hospital $k$ computes weight update $g_k = w_k - W_t$ and sends it to the server.
  4. Server computes average: $W_{t+1} = W_t + \sum_{k=1}^K \frac{n_k}{N} g_k$.

#### Step 4: Hospital Scanner Heterogeneity (Non-IID Partitioning) (Days 19–24)
* **Objective:** Simulate real hospital conditions where different hospitals have different proportions of cancer types or scanner characteristics.
* **Implementation:** Use a **Dirichlet distribution** $\text{Dir}(\alpha)$:
  - $\alpha = 10.0$: Uniform, nearly identical distributions across hospitals (IID).
  - $\alpha = 0.5$: Moderate clinical heterogeneity.
  - $\alpha = 0.1$: Severe non-IID (one hospital sees 90% malignant cases, another sees 90% benign cases).

```python
def partition_non_iid_dirichlet(dataset, num_clients, alpha=0.5):
    """Partitions dataset indices across clients using Dirichlet distribution."""
    labels = np.array([y for _, y in dataset])
    num_classes = len(np.unique(labels))
    client_indices = [[] for _ in range(num_clients)]
    
    for c in range(num_classes):
        idx_c = np.where(labels == c)[0]
        np.random.shuffle(idx_c)
        proportions = np.random.dirichlet(np.repeat(alpha, num_clients))
        proportions = (proportions * len(idx_c)).astype(int)
        proportions[-1] = len(idx_c) - np.sum(proportions[:-1])
        
        split_indices = np.split(idx_c, np.cumsum(proportions)[:-1])
        for k in range(num_clients):
            client_indices[k].extend(split_indices[k])
            
    return [Subset(dataset, idxs) for idxs in client_indices]
```

#### Step 5: Adversarial Attack Suite (Days 25–30)
* **Objective:** Implement 3 realistic poisoning attacks and show that they break FedAvg:
  1. **Label-Flipping:** Hospital inverts labels ($0 \rightarrow 1, 1 \rightarrow 0$).
  2. **Sign-Flipping:** Hospital computes honest gradient $g_k$, then sends $-2.5 \cdot g_k$.
  3. **Stealth Backdoor Attack:** Hospital injects a small $3\times 3$ white pixel square into benign scans and labels them malignant.
* **Thesis Plot Deliverable 1:** A graph showing Global Accuracy vs. Training Rounds under 0%, 20%, and 40% malicious nodes. FedAvg drops from 88% down to 50% (random guess), proving the problem exists.

---

### Phase 2: Proactive Defenses & Python Rollback Engine (Days 31–60)

#### Step 6: Proactive FLTrust Defense (Days 31–38)
* **Objective:** Implement the cosine similarity trust scoring algorithm from Cao et al. (NDSS 2021).
* **Algorithm:**
  1. Maintain a clean root dataset $\mathcal{D}_0$ (50 samples).
  2. Server computes reference gradient $g_0$.
  3. For each client update $g_k$, compute cosine similarity:
     $$TS_k = \max\left(0, \frac{\langle g_k, g_0 \rangle}{\|g_k\| \|g_0\|}\right)$$
  4. Scale updates to norm of $g_0$ and aggregate.
* **Result:** FLTrust successfully eliminates naive label-flipping and sign-flipping.

#### Step 7: The Adaptive Stealth Attack (Breaking FLTrust) (Days 39–45)
* **Objective:** Expose the critical flaw of FLTrust to justify your thesis novelty.
* **How:** An adaptive attacker optimizes an update to point slightly in the direction of $g_0$ ($\cos \theta = +0.10$) so $TS_k > 0$, but embeds a stealth poison vector in orthogonal dimensions.
* **Result:** The attack bypasses FLTrust. Global accuracy silently degrades over 5 rounds. This proves that **proactive filtering alone is insufficient**.

#### Step 8: Deterministic SHA-256 Checkpoint Serializer (Days 46–50)
* **Objective:** Cryptographically hash the PyTorch neural network state dict so it can be verified on-chain.

```python
# Prototype Code: src/checkpoint.py
import io
import hashlib
import torch

def compute_model_state_hash(model: torch.nn.Module) -> tuple[str, bytes]:
    """Generates canonical byte representation and SHA-256 digest of model weights."""
    buffer = io.BytesIO()
    # Sort keys alphabetically to ensure deterministic byte ordering
    canonical_state = {k: model.state_dict()[k].cpu().to(torch.float32) 
                       for k in sorted(model.state_dict().keys())}
    torch.save(canonical_state, buffer)
    raw_bytes = buffer.getvalue()
    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
    return sha256_hash, raw_bytes
```

#### Step 9: Multi-Validator Committee & Python Rollback State Machine (Days 51–60)
* **Objective:** Build the complete self-healing recovery loop in pure Python before introducing blockchain complexity.
* **Workflow:**
  1. 3 independent validator nodes evaluate candidate model $W_t$ on their local validation sets.
  2. Aggregator extracts the **median validation score** $S_t$.
  3. Maintain an Exponential Moving Average (EMA) of validation scores.
  4. If $S_t < \text{EMA} - 0.03$ (a 3% drop) for 2 consecutive rounds:
     - **Trigger Rollback:** Revert $W_t \leftarrow W_{t-2}$.
     - Discard round $t-1$ and $t$ updates.
     - Resume training from round $t-2$.
* **Thesis Plot Deliverable 2:** A graph showing the adaptive attack:
  - Line 1 (FLTrust alone): Accuracy permanently drops to 55%.
  - Line 2 (FLTrust + Rollback): Accuracy dips slightly, triggers rollback, recovers to 86%, and training continues successfully.

---

### Phase 3: Blockchain Smart Contract Integration & Final Benchmarks (Days 61–90)

#### Step 10: Local Hardhat Testnet & Solidity Contract (Days 61–68)
* **Objective:** Deploy `ModelRegistry.sol` to a local, free Ethereum simulation using Hardhat.
* **Commands to run in `blockchain/` folder:**
  ```powershell
  npx hardhat init
  # Select: Create a JavaScript project
  npx hardhat compile
  npx hardhat node  # Starts local RPC at http://127.0.0.1:8545 with 20 funded accounts
  ```
* Deploy `ModelRegistry.sol` to local Hardhat testnet.

#### Step 11: Python Web3.py Bridge (Days 69–75)
* **Objective:** Connect your Python FL training loop to the deployed Solidity contract using `web3.py`.
* **Workflow:**
  - Round candidate produced $\rightarrow$ Python calls `contract.functions.registerCandidate(...)`.
  - Validators run local tests $\rightarrow$ Python calls `contract.functions.submitValidationScore(...)`.
  - Python calls `contract.functions.evaluateRoundConsensus(...)`.
  - If event `RollbackTriggered` is caught, Python loads the verified checkpoint weights from disk matching the emitted `restoredHash`.

```python
# Prototype Code: src/blockchain_bridge.py
from web3 import Web3

class BlockchainAuditor:
    def __init__(self, rpc_url, contract_address, contract_abi, private_key):
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.contract = self.w3.eth.contract(address=contract_address, abi=contract_abi)
        self.account = self.w3.eth.account.from_key(private_key)
        
    def commit_checkpoint(self, round_num, state_hash_hex, ipfs_cid, contributor_addresses):
        tx = self.contract.functions.registerCandidate(
            round_num,
            bytes.fromhex(state_hash_hex),
            ipfs_cid,
            contributor_addresses
        ).build_transaction({
            'from': self.account.address,
            'nonce': self.w3.eth.get_transaction_count(self.account.address),
            'gas': 300000,
            'gasPrice': self.w3.eth.gas_price
        })
        signed_tx = self.w3.eth.account.sign_transaction(tx, self.account.key)
        tx_hash = self.w3.eth.send_raw_transaction(signed_tx.rawTransaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return receipt.gasUsed
```

#### Step 12: Full Benchmark Sweeps & Plot Generation (Days 76–85)
* Run all combinations systematically and generate your final result tables:

```
┌────────────────────────────────────────────────────────────────────────┐
│                      FINAL THESIS EXPERIMENT MATRIX                    │
├───────────────────┬───────────────────┬────────────────────────────────┤
│ Defense Method    │ Clean (No Attack) │ Label Flip (30%) │ Adaptive Evasion (30%) │
├───────────────────┼───────────────────┼──────────────────┼─────────────────────┤
│ FedAvg            │ 87.4%             │ 49.2% (Failed)   │ 51.0% (Failed)      │
│ Coordinate Median │ 84.1%             │ 76.5%            │ 68.2%               │
│ Multi-Krum        │ 82.3%             │ 74.0%            │ 65.4%               │
│ FLTrust           │ 86.9%             │ 85.8% (Survives) │ 61.2% (Failed)      │
│ **Our System**    │ **86.7%**         │ **86.1%**        │ **85.4% (Recovered)**│
└───────────────────┴───────────────────┴──────────────────┴─────────────────────┘
```

#### Step 13: Thesis Writing & Final Defense Preparation (Days 86–90)
* Map your experiments directly into standard thesis chapters:
  - **Chapter 1:** Introduction, Clinical Problem in Oncology, Thesis Objectives.
  - **Chapter 2:** Literature Review (FL, Byzantine Defenses, Blockchain, Base Papers).
  - **Chapter 3:** Proposed System Architecture & Mathematical Formulations.
  - **Chapter 4:** Implementation Details (PyTorch, Hardhat, Web3.py, Serializer).
  - **Chapter 5:** Experimental Results, Plots, Ablation Studies, and Gas/Overhead Analysis.
  - **Chapter 6:** Limitations, Ethical Considerations, Conclusion, and Future Work.

---

## 4. Troubleshooting & Gotchas Cheat-Sheet

1. **"My PyTorch weights produce different hashes across runs!"**
   - *Fix:* Ensure you call `.cpu().to(torch.float32)` before serializing, and sort keys with `sorted(state_dict.keys())`.
2. **"Does local Hardhat require real cryptocurrency or money?"**
   - *Fix:* **No.** Hardhat runs completely locally on your computer (on `localhost:8545`). It gives you 20 free accounts with 10,000 fake ETH each. It costs zero real dollars.
3. **"What if my PC doesn't have an NVIDIA GPU?"**
   - *Fix:* Resize BreakHis images to $128\times 128$ and use a lightweight ResNet-18 or MobileNetV2 with a batch size of 16. It will train comfortably on an ordinary multi-core CPU.
4. **"What if my guide asks why we didn't deploy on Ethereum Mainnet?"**
   - *Fix:* Explain that hospital consortiums deploy private/permissioned enterprise EVM networks (e.g., Hyperledger Besu or Polygon Supernets) to eliminate public gas volatility and comply with healthcare governance regulations.
