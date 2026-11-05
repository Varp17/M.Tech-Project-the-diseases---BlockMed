# SYSTEM KNOWLEDGE VAULT: MATHEMATICAL FORMULAS & HYPERPARAMETER LOCKS

**Purpose:** This document is the immutable vault for all validated mathematical formulas, algorithms, threshold constants, and architecture parameters. **No code modification or temperature change may alter these validated formulas without prior explicit authorization.**

---

## 1. Locked Mathematical Formulations

### Formula 1: FLTrust Trust Bootstrapping Aggregator (NDSS 2021)
* **Objective:** Prevents Byzantine poisoning by assigning trust scores based on gradient alignment with the clean server root update.
* **Server Reference Update:** $g_0^{(t)}$ computed over clean root validation dataset $D_0$.
* **Client Trust Score ($TS_k$):**
  $$TS_k = \text{ReLU}\left( \frac{\langle g_k^{(t)}, g_0^{(t)} \rangle}{\|g_k^{(t)}\| \cdot \|g_0^{(t)}\|} \right) = \max\left(0, \cos(\theta_k)\right)$$
* **Magnitude Normalization:** Prevents malicious clients from scaling poisoned gradients to infinity:
  $$\tilde{g}_k^{(t)} = \frac{\|g_0^{(t)}\|}{\|g_k^{(t)}\|} \cdot g_k^{(t)}$$
* **Trust-Weighted Global Aggregation:**
  $$G^{(t)} = \frac{1}{\sum_{k=1}^{K} TS_k + \epsilon} \sum_{k=1}^{K} TS_k \cdot \tilde{g}_k^{(t)}$$
* **Status:** `LOCKED & VERIFIED` in `src/defenses.py` (`FLTrustAggregator`).

---

### Formula 2: Exponential Moving Average (EMA) Rollback Trigger
* **Objective:** Detects stealth slow-poisoning or sudden adversarial degradation by auditing candidate weights across rotating validator hospitals.
* **EMA Smoothed Accuracy Update:**
  $$\text{Acc}_{\text{EMA}}^{(t)} = \alpha \cdot \text{Acc}_{\text{median}}^{(t)} + (1 - \alpha) \cdot \text{Acc}_{\text{EMA}}^{(t-1)}$$
* **Lock Values:**
  - $\alpha = 0.3$ (Smoothing factor)
  - Rollback Threshold $\tau = 0.07$ (7.0% drop from baseline)
* **Trigger Condition:**
  $$\text{Trigger Rollback if: } \left(\text{Acc}_{\text{EMA}}^{(t)} - \text{Acc}_{\text{median}}^{(t)}\right) > \tau \quad \lor \quad \text{Acc}_{\text{median}}^{(t)} < 0.70$$
* **Autonomous Action:**
  1. Halt state commit.
  2. Discard candidate round weights.
  3. Load last certified checkpoint state dictionary from `checkpoints_live/`.
  4. Quarantine offending Byzantine nodes for 3 consecutive rounds.
* **Status:** `LOCKED & VERIFIED` in `src/validator.py` (`DecentralizedValidatorCommittee`).

---

### Formula 3: Game-Theoretic Dynamic Stake Slashing Formula
* **Objective:** Impose financial penalties on Byzantine nodes that trigger state rollbacks.
* **Stake Penalty:**
  $$\text{Penalty}(k) = \text{Base\_Stake} \cdot \left(1.0 + \gamma \cdot \text{Severity}\right)$$
* **Lock Values:**
  - Base Staked Deposit = 40.0 ETH per hospital center.
  - Slashed Amount on Verified Rollback = 40.0 ETH (100% deposit forfeiture).
  - Total Slashed for 3 Byzantine Centers (0, 1, 2) = $3 \times 40.0 = 120.0$ ETH.
* **Status:** `LOCKED & VERIFIED` in `src/defenses.py` (`DynamicSlashingCalculator`).

---

### Formula 4: Neural Oncology Classifier Architecture & Hyperparameters
* **Objective:** High-speed, laptop-friendly vectorized deep classifier for biopsy feature vectors ($D=64$).
* **Network Layers:**
  - Input Layer: 64 dimensions (nuclear pleomorphism, clump thickness, uniform cell shape, marginal adhesion, single epithelial cell size, bare nuclei, bland chromatin, normal nucleoli, mitoses, scanner noise).
  - Dense Layer 1: $64 \to 32$ neurons + ReLU activation.
  - Dropout / Batch Normalization: Normalized running mean and variance.
  - Dense Layer 2: $32 \to 16$ neurons + ReLU activation.
  - Output Layer: $16 \to 1$ neuron + Sigmoid activation ($\sigma(z) = \frac{1}{1 + e^{-z}}$).
* **Backpropagation & Momentum Gradient Descent Formulation:**
  - Forward Pass:
    $$Z_1 = X W_1 + b_1, \quad A_1 = \max(0, Z_1)$$
    $$Z_2 = A_1 W_2 + b_2, \quad A_2 = \sigma(Z_2) = \frac{1}{1 + e^{-Z_2}}$$
  - Cross-Entropy Loss:
    $$L = -\frac{1}{m} \sum_{i=1}^m \left[ y_i \log(\hat{y}_i + \epsilon) + (1 - y_i) \log(1 - \hat{y}_i + \epsilon) \right] + \frac{\lambda}{2} \left(\|W_1\|_F^2 + \|W_2\|_F^2\right)$$
  - Analytical Gradients:
    $$dZ_2 = A_2 - Y, \quad dW_2 = \frac{1}{m} A_1^T dZ_2 + \lambda W_2, \quad db_2 = \frac{1}{m} \sum dZ_2$$
    $$dA_1 = dZ_2 W_2^T, \quad dZ_1 = dA_1 \odot \mathbb{I}(A_1 > 0)$$
    $$dW_1 = \frac{1}{m} X^T dZ_1 + \lambda W_1, \quad db_1 = \frac{1}{m} \sum dZ_1$$
  - Momentum Velocity Buffers ($\beta = 0.85$):
    $$v_{W} = \beta \cdot v_{W} + (1 - \beta) \cdot dW, \quad W \leftarrow W - \eta \cdot v_{W}$$
  - Quality Improvement Metric:
    $$\Delta L_{\text{reduction}} = \frac{L_{\text{initial}} - L_{\text{final}}}{L_{\text{initial}} + 10^{-9}} \times 100\%$$
    $$\|G\|_2 = \sqrt{\frac{1}{T} \sum_{t=1}^T \left( \|dW_1^{(t)}\|_2^2 + \|dW_2^{(t)}\|_2^2 \right)}$$
* **Locked Training Hyperparameters:**
  - Optimizer: Mini-batch Momentum SGD ($\beta = 0.85$).
  - Learning Rate: $\eta = 0.05$.
  - Weight Decay (L2 Regularization): $\lambda = 10^{-4}$.
  - Batch Size: 32 samples.
  - Local Epochs: 2 epochs per federated round.
  - Target Diagnostic Accuracy: $\ge 95\% - 98\%$.
* **Status:** `LOCKED & VERIFIED` in `src/models.py` (`NumPyOncologyClassifier`).

---

### Formula 5: Interpretability & Grad-CAM Attention Heatmap
* **Objective:** Generates explainable saliency heatmaps highlighting which cellular features contributed to the malignant vs. benign classification.
* **Feature Importance Vector:**
  $$A_i = \text{ReLU}\left( x_i \cdot W_{1, i, :} \cdot W_{2, :, 1} \right)$$
* **Gaussian Spatial Projection:**
  $$H(x, y) = \sum_{i=1}^{D} A_i \cdot \exp\left( -\frac{(x - \mu_{x, i})^2 + (y - \mu_{y, i})^2}{2\sigma^2} \right)$$
* **Normalized Visual Heatmap:**
  $$\tilde{H}(x, y) = \frac{H(x, y) - \min(H)}{\max(H) - \min(H) + \epsilon} \times 255$$
* **Status:** `LOCKED & VERIFIED` in `src/inference.py` (`ClinicalCopilotEngine`).

---

### Formula 6: Unsupervised Disease Phenotype Clustering & Gradient Anomaly Scoring
* **Objective:** Discovers latent disease subtypes across unlabeled patient cohorts and detects anomalous hospital updates without supervision.
* **Vectorized K-Means Objective (Inertia Minimization):**
  $$J = \sum_{j=1}^{K} \sum_{x_i \in C_j} \|x_i - \mu_j\|_2^2, \quad \mu_j = \frac{1}{|C_j|} \sum_{x_i \in C_j} x_i$$
* **Unsupervised Byzantine Gradient Anomaly Scoring (Median Absolute Deviation):**
  $$d_i = \|g_i - \text{median}(\{g_k\})\|_2$$
  $$\text{MAD} = \text{median}\left(|d_i - \text{median}(d)|\right) + \epsilon$$
  $$\text{Anomaly Flag} = \mathbb{I}\left(d_i > \text{median}(d) + 2.5 \cdot \text{MAD}\right)$$
* **Status:** `LOCKED & VERIFIED` in `src/unsupervised.py` (`UnsupervisedPhenotypeEngine`).

---

## 2. Global Random Seeds & Deterministic Reproducibility

| Component | Seed Value | Rationale |
|---|---|---|
| Dataset Synthetic Hyperplane | `seed = 42` | Ensures identical clinical distribution across runs |
| Hospital Client Data Splitting | `seed = 42 + h_id` | Simulates heterogeneous scanner distributions across 10 centers |
| Benchmark Presets | `seed = 101` | Reproduces identical Fibroadenoma & IDC test cases |
| Initial Weights Initialization | Xavier / Glorot Normal | Ensures healthy gradient flow with zero vanishing gradients |
