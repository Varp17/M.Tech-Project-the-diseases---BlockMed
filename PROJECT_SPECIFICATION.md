# PROJECT SPECIFICATION: INDIA'S COMMUNITY CLINICAL AI & FEDERATED LEARNING PLATFORM

**Platform Title:** *Self-Healing Blockchain-Orchestrated Federated Learning Platform for Multi-Hospital Clinical AI*  
**Academic & National Initiative:** Indian Community Medical Intelligence & Decentralized Healthcare Network  
**Target Audience:** Medical Students, Resident Doctors, Oncology Researchers, and Healthcare Administrators  
**Maintainer:** M.Tech Research and Development Team  
**Last Updated:** October 2026  

---

## 1. System Vision & Objective

The objective of this initiative is to build a high-performance, decentralized, community-driven clinical intelligence platform tailored for Indian healthcare ecosystems. The platform addresses critical challenges in medical AI:

1. **Collaborative Learning without Data Centralization**: Indian tertiary cancer and research hospitals (e.g., Tata Memorial Mumbai, AIIMS New Delhi, Apollo Chennai, CMC Vellore) cannot share sensitive raw patient records due to privacy regulations (DISHA, HIPAA, GDPR). Federated Learning enables shared consensus intelligence while patient scans remain strictly local.
2. **Autonomous Self-Healing Against Poisoning Attacks**: Standard federated learning collapses if even 20–30% of nodes are compromised or submit corrupted gradients. This system integrates on-chain multi-validator auditing and **automatic state rollback** to revert poisoned models to certified checkpoints.
3. **Clinical Decision Support & Case Memory Matching**: Resident doctors and students can input biopsy profiles, X-rays, or clinical parameters. The system not only predicts diagnostic outcomes with high confidence (>95%) but also retrieves historical similar patient profiles and treatment outcomes from the memory bank.
4. **Laptop-Optimized Execution**: Designed specifically to run on consumer hardware (standard laptops with 8GB–16GB RAM and CPU/modest GPU) using vectorized parameter mathematics and decoupled embeddings without freezing system resources.

---

## 2. High-Level Architecture

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                    REACT CLINICAL DASHBOARD (Vite + Modern UI)                         │
│  - Consortium Hospital Network Topology (10 Indian Cancer Centers)                     │
│  - Byzantine Poisoning Simulator & Autonomous State Rollback Alerts                   │
│  - Diagnostic Copilot Gateway (Biopsy Vector / Image Heatmap / Case Memory)            │
│  - Cryptographic Blockchain Audit Ledger & Literature Defense Matrix                   │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │ REST API / JSON (Port 8000)
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   PYTHON BACKEND ENGINE (FastAPI Microservices)                        │
│  - REST Endpoints (/api/status, /api/predict, /api/simulate-step, /api/hospitals)       │
│  - Interactive Swagger / OpenAPI Specification (/docs)                                │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                       FEDERATED LEARNING & BYZANTINE DEFENSE LAYER                     │
│  - FLTrust Trust Bootstrapping Aggregator (Server Root Cosine Guidance)                │
│  - Multi-Validator Committee (Rotating M-of-N Evaluation Nodes)                         │
│  - Dynamic Stake Slashing Engine (40 ETH forfeiture per Byzantine center)             │
│  - Checkpoint Manager (SHA-256 State Anchoring & Deterministic Rollback)              │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                       CLINICAL INFERENCE & CASE RETRIEVAL ENGINE                       │
│  - NumPy Oncology Deep Classifier (Nuclear Pleomorphism & Feature Analysis)           │
│  - Interpretability Engine (Synthetic Grad-CAM Whole-Slide Attention Heatmaps)         │
│  - Case Memory Matcher (Cosine Vector Similarity across Historical Diagnoses)          │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Technology Stack

* **Frontend**: React 19, Vite, Lucide Icons, Glassmorphism Dark Theme, Plus Jakarta Sans & JetBrains Mono typography.
* **Backend API**: Python 3.10+, FastAPI, Uvicorn, Pydantic type validation.
* **Scientific Computing**: NumPy (vectorized parameter updates and gradient mathematics), Matplotlib (Grad-CAM visualization).
* **Blockchain Simulation**: Cryptographic SHA-256 state hashing, tamper-evident checkpoint chaining, validator voting, and game-theoretic stake slashing.
* **Deployment**: Universal zero-dependency cross-platform launcher (`start.py` and `START_PLATFORM.bat`).

---

## 4. Current Operational Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Serves compiled modern React production dashboard. |
| `GET` | `/docs` | Interactive Swagger / OpenAPI documentation for thesis defense. |
| `GET` | `/api/status` | Real-time telemetry: accuracy, F1-score, active nodes, slashed stake, attack state. |
| `GET` | `/api/hospitals` | Metadata and status of the 10 consortium medical centers and scanners. |
| `GET` | `/api/samples` | Curated clinical biopsy benchmark cases for 1-click evaluation. |
| `POST` | `/api/predict` | Executes neural diagnostic inference and returns prediction, probability, and Grad-CAM heatmap. |
| `POST` | `/api/simulate-step` | Steps 1 federated learning round (honest trust bootstrapping or Byzantine attack injection). |
| `POST` | `/api/reset` | Resets simulation parameters to Genesis Round 1 state. |
| `GET` | `/api/audit-export` | Exports full cryptographic blockchain ledger as JSON. |
