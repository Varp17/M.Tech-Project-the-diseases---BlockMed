# DOCUMENT 8: Zero-to-Hero Foundational Learning Curriculum

**Project Title:** *A Self-Healing Blockchain-Orchestrated Federated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology*  
**Student Companion Guide:** Plain English Foundations, Intuitive Analogies, and Numerical Toy Examples  

---

## 1. Core Intuition: The 6 Concepts You Must Master

Do not feel intimidated by academic jargon. Every single concept in this project can be understood with simple visual intuition and everyday analogies.

---

### Concept 1: What is a Tensor?
In PyTorch, a **tensor** is simply a multi-dimensional grid of numbers:
* **0D Tensor (Scalar):** Just one number, e.g., `accuracy = 0.88`
* **1D Tensor (Vector):** A line of numbers, e.g., `biopsy_features = [0.45, 1.20, 0.05]`
* **2D Tensor (Matrix):** A grid of numbers with rows and columns, e.g., a grayscale image:
  $$\begin{bmatrix} 255 & 128 & 0 \\ 100 & 50 & 25 \end{bmatrix}$$
* **3D Tensor:** An RGB color image (Red channel, Green channel, Blue channel).
* **4D Tensor (Batch of images):** `[Batch_Size, Channels, Height, Width]`, e.g., `[16, 3, 128, 128]` represents a batch of 16 color biopsy images resized to $128 \times 128$ pixels.

---

### Concept 2: What is Gradient Descent & Backpropagation?
* **The Analogy:** Imagine you are blindfolded on top of a foggy mountain (the loss/error). Your goal is to reach the lowest valley (zero cancer misdiagnoses).
* **How it Works:**
  1. You feel the slope of the ground beneath your boots (this slope is the **gradient**).
  2. You take a small step downward against the steepest uphill slope (this step size is the **learning rate** $\eta$).
  3. **Backpropagation** is simply the calculus chain rule that tells every individual artificial neuron in your ResNet how much it contributed to the error, so it adjusts its weights in the right direction.

---

### Concept 3: Federated Averaging (FedAvg) Explained with a Toy Example
Imagine three hospitals collaborating to train a 2-parameter model: $W = [w_1, w_2]$.

```
Hospital A (100 scans)   Hospital B (200 scans)   Hospital C (100 scans)
Local Update:            Local Update:            Local Update:
g_A = [+2.0, -1.0]       g_B = [+1.0, -2.0]       g_C = [+3.0, -1.0]
```

Total scans across all hospitals: $N = 100 + 200 + 100 = 400$.
Weights allocated to each hospital:
* Hospital A weight: $p_A = 100 / 400 = 0.25$
* Hospital B weight: $p_B = 200 / 400 = 0.50$
* Hospital C weight: $p_C = 100 / 400 = 0.25$

**The Server Averages Them:**
$$G = (0.25 \times g_A) + (0.50 \times g_B) + (0.25 \times g_C)$$
$$G[0] = (0.25 \times 2.0) + (0.50 \times 1.0) + (0.25 \times 3.0) = 0.50 + 0.50 + 0.75 = \mathbf{+1.75}$$
$$G[1] = (0.25 \times -1.0) + (0.50 \times -2.0) + (0.25 \times -1.0) = -0.25 - 1.00 - 0.25 = \mathbf{-1.50}$$

The global model updates its weights: $W_{new} = W_{old} + G$. **Notice: No hospital ever shared a single patient image!**

---

### Concept 4: What is Cosine Similarity (FLTrust)?
Cosine similarity measures the **direction** between two vectors, completely ignoring their length:
$$\cos(\theta) = \frac{A \cdot B}{\|A\| \|B\|}$$

```
    A (Honest Update)           B (Malicious Sign-Flip)       C (Perpendicular / Unrelated)
         ▲                                                           ▲
         │                                                           │
         │ \ θ = 0° (cos θ = +1.0)                                   │ θ = 90° (cos θ = 0.0)
         │  \                                                        │
         ▼   ▼                                   ────────────┼──────────────►
    Same Direction: ACCEPT              Opposite Direction: REJECT   Unrelated: REJECT
```

* If a hospital sends updates pointing in the same direction as the clean reference $g_0$: $\cos \theta > 0 \rightarrow$ **Trust Score $> 0$ (Accepted)**.
* If a hospital flips signs or inverts labels: $\cos \theta < 0 \rightarrow$ **Trust Score $= 0$ (Discarded completely)**.

---

### Concept 5: What is SHA-256 Checkpointing?
A cryptographic hash function is a **one-way digital fingerprint**.
* If you pass 50 megabytes of PyTorch neural network weights into SHA-256:
  `SHA256(weights) -> "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"`
* If an attacker modifies even a single microscopic decimal place (e.g., changing $0.00412$ to $0.00413$):
  The resulting hash becomes completely unrecognizable:
  `SHA256(tampered) -> "8f434346648f6b96df89dda901c5176b10a6d83961dd3c1ac88b59b2dc327aa4"`

**Why this matters on Blockchain:**
The blockchain stores only the 64-character hash string. When a hospital downloads the weights from IPFS or disk, it recalculates the hash. If the hashes match, the hospital has 100% mathematical certainty the weights are authentic and have never been tampered with.

---

### Concept 6: What is a Smart Contract, Hardhat, and Web3.py?
* **Smart Contract:** Think of a vending machine. If you insert $1.00 and press B4, the machine *automatically* dispenses a soda. No human cashier can stop it or alter the rules. A Solidity smart contract is code on a blockchain that executes automatically when predefined conditions are met (e.g., if validation score drops for 2 rounds, trigger rollback).
* **Hardhat:** A free software tool that creates a private Ethereum blockchain running entirely on your own laptop (`localhost:8545`). It gives you 20 test accounts, each funded with 10,000 free test ETH. It costs zero real dollars.
* **Web3.py:** A Python library that allows your PyTorch script to talk to Hardhat. It lets Python call functions in your smart contract just like normal Python methods:
  `contract.functions.triggerRollback().transact()`

---

## 2. Weekly Self-Check Milestones

Use this checklist to track your personal progress:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        LEARNING MILESTONE LOG                          │
├──────┬─────────────────────────────────────────────────┬───────────────┤
│ Week │ Target Milestone                                │ Check when done│
├──────┼─────────────────────────────────────────────────┼───────────────┤
│ W1   │ Run PyTorch script loading BreakHis images      │ [ ]           │
│ W2   │ Train ResNet-18 centralized baseline to 85%+ F1 │ [ ]           │
│ W3   │ Run 5-client FedAvg simulation in Python        │ [ ]           │
│ W4   │ Simulate label-flipping; see accuracy drop      │ [ ]           │
│ W5   │ Implement FLTrust; see accuracy survive attacks │ [ ]           │
│ W6   │ Implement adaptive stealth poison; break FLTrust│ [ ]           │
│ W7   │ Compute SHA-256 hash of PyTorch state_dict      │ [ ]           │
│ W8   │ Code simulated rollback in pure Python          │ [ ]           │
│ W9   │ Install Hardhat and compile ModelRegistry.sol   │ [ ]           │
│ W10  │ Call smart contract functions from Python Web3  │ [ ]           │
│ W11  │ Plot comparative graphs (FedAvg vs Our System)  │ [ ]           │
│ W12  │ Assemble thesis chapters & rehearse slides      │ [ ]           │
└──────┴─────────────────────────────────────────────────┴───────────────┘
```

You now have every single tool, mathematical proof, dataset specification, and execution step needed to ace your M.Tech project. Take it one day at a time, build with confidence, and never doubt your ability to master this material.
