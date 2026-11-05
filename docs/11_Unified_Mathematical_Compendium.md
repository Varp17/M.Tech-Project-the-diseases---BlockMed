# DOCUMENT 11: Unified Mathematical Compendium & Algorithmic Formulations

**Project Title:** *A Self-Healing Blockchain-Orchestrated Federated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology*  
**Document Purpose:** Complete Mathematical Reference Manual, Equations, Notation, and Algorithmic Proofs  

---

## 1. Table of Mathematical Notation

| Symbol | Mathematical Domain | Description & Dimension |
|---|---|---|
| $K$ | $\mathbb{N}^+$ | Total number of participating hospital nodes ($K \ge 5$) |
| $M$ | $\mathbb{N}^+$ | Number of validators in the evaluation committee ($M \in \{3, 5, 7\}$) |
| $\mathcal{D}_k$ | $\{(x_i, y_i)\}_{i=1}^{n_k}$ | Private oncology dataset at hospital $k$ ($n_k = |\mathcal{D}_k|$) |
| $\mathcal{D}_0$ | $\{(x_j, y_j)\}_{j=1}^{n_0}$ | Curated public reference root dataset at aggregator ($n_0 \ll n_k$) |
| $W^{(t)}$ | $\mathbb{R}^d$ | Global model parameter vector at round $t$ ($d \approx 11.7 \times 10^6$ for ResNet-18) |
| $w_k^{(t)}$ | $\mathbb{R}^d$ | Local model parameter vector trained at hospital $k$ in round $t$ |
| $g_k^{(t)}$ | $\mathbb{R}^d$ | Client parameter update vector: $g_k^{(t)} = w_k^{(t)} - W^{(t-1)}$ |
| $g_0^{(t)}$ | $\mathbb{R}^d$ | Aggregator reference update vector computed on root dataset $\mathcal{D}_0$ |
| $TS_k^{(t)}$ | $\mathbb{R}_{\ge 0}$ | Trust score assigned to client $k$ based on cosine similarity ($TS_k \in [0, 1]$) |
| $\tilde{g}_k^{(t)}$ | $\mathbb{R}^d$ | Magnitude-normalized gradient vector for client $k$ |
| $H^{(t)}$ | $\{0, 1\}^{256}$ | Canonical SHA-256 state hash of candidate model $W^{(t)}$ |
| $S_m^{(t)}$ | $[0, 10000]$ | Scaled validation diagnostic score submitted by validator $m$ (basis points) |
| $\bar{S}^{(t)}$ | $[0, 10000]$ | Byzantine-resilient median of committee validation scores |
| $\mu_{\text{EMA}}^{(t)}$ | $\mathbb{R}^+$ | Exponential Moving Average of historical validation scores |
| $\beta$ | $[0, 1]$ | EMA memory smoothing factor ($\beta = 0.85$) |
| $\delta$ | $\mathbb{R}^+$ | Permitted degradation tolerance before marking an anomaly ($\delta = 300 = 3\%$) |
| $k$ | $\mathbb{N}^+$ | Consecutive anomaly persistence window required to trigger rollback ($k = 2$) |
| $C^{(t)}$ | $\mathbb{N}_0$ | Anomaly counter tracking consecutive performance degradation rounds |

---

## 2. Phase 1: Hospital Local Training & Optimization

### 2.1 The Clinical Empirical Risk Function
Each hospital $k$ optimizes its local model $w$ on its private dataset $\mathcal{D}_k$ using Cross-Entropy Loss with Label Smoothing:
$$\mathcal{L}_k(w) = - \frac{1}{n_k} \sum_{i=1}^{n_k} \left[ y_i \log(\hat{y}_i) + (1 - y_i) \log(1 - \hat{y}_i) \right]$$
where $\hat{y}_i = \sigma(f(x_i; w)) = \frac{1}{1 + e^{-f(x_i; w)}}$ is the predicted probability of malignancy.

### 2.2 Local Mini-Batch Stochastic Gradient Descent (SGD)
For each local epoch $e \in \{1, \dots, E\}$ and mini-batch $\mathcal{B} \subset \mathcal{D}_k$:
$$w \leftarrow w - \eta_{local} \cdot \left( \frac{1}{|\mathcal{B}|} \sum_{x \in \mathcal{B}} \nabla_w \ell(f(x; w), y) + 2\lambda_{reg} w \right)$$
At the conclusion of $E$ epochs, hospital $k$ produces model $w_k^{(t)}$.
The client pseudo-gradient submitted to the aggregator is:
$$g_k^{(t)} = w_k^{(t)} - W^{(t-1)}$$

---

## 3. Phase 2: Proactive Trust-Bootstrapped Aggregation (FLTrust)

### 3.1 Server Reference Update
The coordinator executes a centralized training step on the clean public root dataset $\mathcal{D}_0$:
$$w_0^{(t)} = W^{(t-1)} - \eta_0 \nabla_w \mathcal{L}_0(W^{(t-1)}; \mathcal{D}_0)$$
$$g_0^{(t)} = w_0^{(t)} - W^{(t-1)}$$

### 3.2 Cosine Trust Scoring
The raw geometric cosine angle between client update $g_k^{(t)}$ and reference $g_0^{(t)}$ is:
$$\cos(\theta_k^{(t)}) = \frac{\langle g_k^{(t)}, g_0^{(t)} \rangle}{\|g_k^{(t)}\|_2 \cdot \|g_0^{(t)}\|_2} = \frac{\sum_{j=1}^d g_{k, j}^{(t)} \cdot g_{0, j}^{(t)}}{\sqrt{\sum_{j=1}^d (g_{k, j}^{(t)})^2} \cdot \sqrt{\sum_{j=1}^d (g_{0, j}^{(t)})^2}}$$
The non-negative trust score clips negative directions (which indicate adversarial or conflicting updates):
$$TS_k^{(t)} = \text{ReLU}\left( \cos(\theta_k^{(t)}) \right) = \max\left(0, \cos(\theta_k^{(t)})\right)$$

### 3.3 Magnitude Normalization
To prevent malicious updates from scaling up update magnitudes to dominate the global model:
$$\tilde{g}_k^{(t)} = \frac{\|g_0^{(t)}\|_2}{\|g_k^{(t)}\|_2 + \epsilon} \cdot g_k^{(t)}$$

### 3.4 Aggregation Formula
The candidate global update is the trust-weighted sum of normalized updates:
$$G^{(t)} = \frac{1}{\sum_{j=1}^K TS_j^{(t)} + \epsilon} \sum_{k=1}^K TS_k^{(t)} \cdot \tilde{g}_k^{(t)}$$
Candidate model weights for round $t$:
$$W^{(t)} = W^{(t-1)} + \eta_{global} \cdot G^{(t)}$$

---

## 4. Phase 3: Cryptographic Canonical State Serialization & SHA-256 Digest

To ensure identical cryptographic hashes across heterogeneous operating systems (Windows, Linux, macOS) and hardware (CPU vs CUDA), tensors are transformed via a **Canonical Mapping Function** $\Phi$:

$$\Phi: \mathbb{R}^d \longrightarrow \{0, 1\}^{32 \times d}$$
1. **Alphabetical Parameter Key Ordering:**
   $$\mathcal{K} = \text{Sort}(\text{keys}(W^{(t)})) = (k_1, k_2, \dots, k_L)$$
2. **Deterministic Little-Endian Floating-Point Encoding:**
   $$\text{Bytes}(W^{(t)}) = \bigoplus_{l=1}^L \text{Float32LE}\left( W^{(t)}[k_l] \right)$$
3. **SHA-256 Digest Computation:**
   $$H^{(t)} = \text{SHA-256}\left( \text{Bytes}(W^{(t)}) \right) \in \{0, 1\}^{256}$$

---

## 5. Phase 4: Decentralized Consensus, Byzantine Median, and Rollback

### 5.1 Validator Diagnostic Scoring Function
Each validator $m \in \{1, \dots, M\}$ evaluates $W^{(t)}$ on its private validation partition $\mathcal{D}_m^{val}$, computing the Harmonic Mean of Sensitivity and Specificity (Balanced Clinical Diagnostic Score):
$$\text{Sens}_m = \frac{TP_m}{TP_m + FN_m}, \quad \text{Spec}_m = \frac{TN_m}{TN_m + FP_m}$$
$$S_m^{(t)} = \left\lfloor 10^4 \times \frac{2 \cdot \text{Sens}_m \cdot \text{Spec}_m}{\text{Sens}_m + \text{Spec}_m} \right\rfloor \in [0, 10000]$$

### 5.2 Byzantine-Resilient Median Consensual Estimator
The smart contract sorts the array of reported validator scores:
$$\mathcal{S}_{(sorted)} = \left( S_{(1)}^{(t)} \le S_{(2)}^{(t)} \le \dots \le S_{(M)}^{(t)} \right)$$
$$\bar{S}^{(t)} = S_{(\lceil M/2 \rceil)}^{(t)}$$

*Byzantine Resilience Lemma:* If the number of malicious validators $m_{val} < \lceil M/2 \rceil$, then:
$$\min_{h \in \text{Honest}} S_h^{(t)} \le \bar{S}^{(t)} \le \max_{h \in \text{Honest}} S_h^{(t)}$$
The aggregated score is strictly bounded by the evaluations of honest clinical institutions.

### 5.3 Exponential Moving Average (EMA) & Anomaly Tracking
Historical performance expectation is maintained via an EMA recurrence relation:
$$\mu_{\text{EMA}}^{(t)} = \begin{cases} 
\bar{S}^{(t)} & \text{if } t = 1 \\ 
\beta \cdot \mu_{\text{EMA}}^{(t-1)} + (1 - \beta) \cdot \bar{S}^{(t)} & \text{if } t > 1 \text{ and } \Delta^{(t)} \le \delta 
\end{cases}$$
The performance differential is:
$$\Delta^{(t)} = \mu_{\text{EMA}}^{(t-1)} - \bar{S}^{(t)}$$

The anomaly counter updates according to:
$$C^{(t)} = \begin{cases} 
C^{(t-1)} + 1 & \text{if } \Delta^{(t)} > \delta \\ 
\max(0, C^{(t-1)} - 1) & \text{if } \Delta^{(t)} \le \delta 
\end{cases}$$

### 5.4 The Rollback State Transition Function
$$\text{NextState}(t) = \begin{cases} 
\text{ROLLBACK}(t - k) & \text{if } C^{(t)} \ge k \\ 
\text{FINALIZED}(t) & \text{if } C^{(t)} < k 
\end{cases}$$

---

## 6. Phase 5: Cryptoeconomic Game Theory & Slashing Invariant

Let hospital node $i$ decide whether to act honestly ($a = H$) or inject adversarial poison ($a = P$).
* If $a = H$: Node receives round reward $R > 0$. Expected utility:
  $$U(H) = R$$
* If $a = P$: Node attempts to corrupt the cancer diagnosis model (adversarial sabotage value $V_{sabotage} > 0$).
  - Probability of evading proactive filter: $p_{evade}$.
  - Probability of evading multi-validator rollback: $p_{undetected}$.
  - In our architecture:
    $$p_{undetected} = P\left(\bar{S}^{(t)} \ge \mu_{\text{EMA}} - \delta\right) \approx 0 \quad (\text{under diagnostic degradation})$$
  - If caught, node loses its staked security bond $B_{stake} \gg R$.
  - Expected utility of attack:
    $$U(P) = p_{undetected} \cdot V_{sabotage} - (1 - p_{undetected}) \cdot B_{stake}$$

**Subgame Perfect Equilibrium:**
Since $B_{stake} > \frac{p_{undetected}}{1 - p_{undetected}} V_{sabotage}$, we have:
$$U(H) > U(P)$$
Honest clinical participation is the **strictly dominant strategy** for all rational participants in the consortium.
