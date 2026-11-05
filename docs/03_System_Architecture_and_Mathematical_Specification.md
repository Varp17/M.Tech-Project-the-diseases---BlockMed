# DOCUMENT 3: System Architecture & Mathematical Specification

**Project Title:** *A Self-Healing Blockchain-Orchestrated Federated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology*  
**Specification Version:** 1.0 (Formal Engineering & Mathematical Specification)  

---

## 1. System Topology & Architectural Entities

The framework consists of five distinct architectural entities operating across two decoupled execution planes: the **Off-Chain Plane** (high-throughput neural computation and storage) and the **On-Chain Plane** (deterministic state machine, consensus, and slashing).

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                       OFF-CHAIN PLANE                                           │
├────────────────────────────┬─────────────────────────────┬──────────────────────────────────────┤
│ Participating Hospitals    │ Aggregation Node            │ Multi-Validator Committee            │
│ (Clients H_1 ... H_K)      │ (Coordinator)               │ (Validators V_1 ... V_M)             │
│ • Local oncology data D_k  │ • Computes reference g_0    │ • Held-out validation data D_m       │
│ • Trains ResNet/CNN        │ • Computes FLTrust scores   │ • Evaluates candidate W_t            │
│ • Submits model updates    │ • Serializes canonical bytes│ • Generates cryptographic receipts   │
│                            │ • Uploads weights to IPFS   │   (Score, Round, Signature)          │
└────────────────────────────┴──────────────┬──────────────┴───────────────────┬──────────────────┘
                                            │                                  │
                                            ▼ State Hash & CID                 ▼ Signed Scores
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                       ON-CHAIN PLANE                                            │
│                            (Solidity Smart Contract State Machine)                              │
├─────────────────────────────────────────────────────────────────────────────────────────────────┤
│ ModelRegistry & Rollback Governance Contract:                                                   │
│ 1. State Tracking: Tracks round t, canonical hash H_t, IPFS CID pointer, and validator deposits  │
│ 2. Consensus Logic: Calculates Byzantine-resilient median validation score S_t                  │
│ 3. Rollback Evaluator: Evaluates EMA degradation condition over k consecutive rounds            │
│ 4. State Reversion: Reverts active model pointer to H_(t-k); slashes offending client stakes    │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Mathematical Formulations & Protocols

### 2.1 Hospital Local Training & Parameter Update
Each participating hospital $k \in \{1, 2, \dots, K\}$ possesses a private clinical dataset $\mathcal{D}_k = \{(x_i, y_i)\}_{i=1}^{n_k}$, where $x_i$ denotes a histopathology or CT image and $y_i \in \{0, 1\}$ denotes diagnosis (e.g., Benign vs. Malignant).

At round $t$, hospital $k$ receives the verified global model weights $W^{(t-1)}$ from the network. It executes $E$ epochs of local Stochastic Gradient Descent (SGD) minimizing local empirical risk:
$$\mathcal{L}_k(w) = \frac{1}{n_k} \sum_{i=1}^{n_k} \ell(f(x_i; w), y_i)$$
The resulting local model is $w_k^{(t)}$. The local update vector (pseudo-gradient) sent by hospital $k$ is:
$$g_k^{(t)} = w_k^{(t)} - W^{(t-1)}$$

---

### 2.2 Proactive Trust-Bootstrapping (FLTrust Filtering)
To prevent obvious Byzantine attacks from overwhelming the model upfront, the aggregator evaluates client updates against a clean reference update $g_0^{(t)}$.

1. **Server Reference Gradient:** Computed on a small, curated public root dataset $\mathcal{D}_0$ ($|\mathcal{D}_0| \ll |\mathcal{D}_k|$):
   $$g_0^{(t)} = \text{TrainStep}(W^{(t-1)}; \mathcal{D}_0) - W^{(t-1)}$$

2. **Trust Score Formulation:** For each client update $g_k^{(t)}$, compute the normalized cosine similarity clipped at zero via ReLU:
   $$TS_k^{(t)} = \text{ReLU}\left( \frac{\langle g_k^{(t)}, g_0^{(t)} \rangle}{\|g_k^{(t)}\|_2 \cdot \|g_0^{(t)}\|_2} \right)$$
   * If an update points in the opposite direction ($\cos \theta < 0$, e.g., sign-flipping or malicious label-flipping), $TS_k^{(t)} = 0$.

3. **Magnitude Normalization:** To prevent malicious clients from inflating gradient magnitudes (model replacement attack), client updates are rescaled to match the server gradient norm:
   $$\tilde{g}_k^{(t)} = \frac{\|g_0^{(t)}\|_2}{\|g_k^{(t)}\|_2} g_k^{(t)}$$

4. **Trust-Weighted Aggregation:** The candidate global update $G^{(t)}$ is computed as:
   $$G^{(t)} = \frac{1}{\sum_{j=1}^K TS_j^{(t)} + \epsilon} \sum_{k=1}^K TS_k^{(t)} \tilde{g}_k^{(t)}$$
   The candidate global model weights are:
   $$W^{(t)} = W^{(t-1)} + \eta G^{(t)}$$
   where $\eta$ is the global learning rate.

---

### 2.3 Deterministic Canonical Serialization & SHA-256 Anchoring
Floating-point tensors across different OS/CUDA environments can produce non-deterministic byte streams. To ensure cryptographic integrity on the blockchain, serialization must be **strictly canonical**:

1. **Canonical Tensor Flattening:**
   All parameter matrices $\theta \in W^{(t)}$ are ordered alphabetically by parameter key (`model.state_dict().keys()`).
2. **Deterministic IEEE 754 Conversion:**
   Parameters are cast to standard 32-bit floating-point (`float32`) with fixed little-endian byte ordering.
3. **Cryptographic State Hash:**
   $$\text{Bytes}^{(t)} = \text{SerializeCanonical}(W^{(t)})$$
   $$H^{(t)} = \text{SHA-256}(\text{Bytes}^{(t)}) \in \{0, 1\}^{256}$$
4. **Off-Chain Persistence:**
   The full weights $\text{Bytes}^{(t)}$ are uploaded to off-chain storage (IPFS or decentralized store), yielding Content Identifier $\text{CID}^{(t)}$.
5. **On-Chain Commitment:**
   The tuple $(t, H^{(t)}, \text{CID}^{(t)})$ is submitted to the smart contract via transaction `commitRoundCandidate()`.

---

### 2.4 Decentralized Multi-Validator Committee Evaluation
A rotating committee of $M$ independent validator hospitals $\{V_1, V_2, \dots, V_M\}$ downloads candidate model $W^{(t)}$ using $\text{CID}^{(t)}$, verifies that $\text{SHA-256}(\text{Weights}) == H^{(t)}$, and evaluates the model on their local clinical validation set $\mathcal{D}_m^{val}$.

1. **Clinical Diagnostic Metric:**
   Each validator computes the Macro F1-Score or Clinical Sensitivity (Recall):
   $$S_m^{(t)} = \frac{2 \cdot \text{Precision}_m \cdot \text{Recall}_m}{\text{Precision}_m + \text{Recall}_m} \times 10^4 \quad (\text{scaled to integer basis points for EVM})$$
2. **Cryptographic Validation Receipt:**
   Each validator signs a structured message:
   $$\sigma_m^{(t)} = \text{Sign}_{sk_m}\left( \text{keccak256}(t, H^{(t)}, S_m^{(t)}) \right)$$
   and submits $(t, S_m^{(t)}, \sigma_m^{(t)})$ to the smart contract.
3. **On-Chain Byzantine-Resilient Median:**
   The smart contract collects the array of reported scores $\mathcal{S}^{(t)} = \{S_1^{(t)}, S_2^{(t)}, \dots, S_M^{(t)}\}$, sorts them on-chain, and extracts the median score:
   $$\bar{S}^{(t)} = \text{Median}(\mathcal{S}^{(t)})$$
   *Mathematical Guarantee:* As long as fewer than $M/2$ validators are Byzantine, the median score $\bar{S}^{(t)}$ is strictly bounded within the range of honest validator assessments.

---

### 2.5 The Exponential Moving Average (EMA) & Rollback State Machine
Single-round validation scores in medical imaging naturally fluctuate due to batch stochasticity and non-IID scanner variations. A static absolute threshold results in disastrous false rollbacks. We therefore define a dynamic **Exponential Moving Average (EMA)** baseline:

1. **EMA Baseline Calculation:**
   $$\mu_{\text{EMA}}^{(t)} = \beta \cdot \mu_{\text{EMA}}^{(t-1)} + (1 - \beta) \cdot \bar{S}^{(t)}$$
   where $\beta \in [0.85, 0.95]$ is the smoothing factor.

2. **Degradation Detection:**
   In round $t$, compute performance drop relative to historical expectations:
   $$\Delta^{(t)} = \mu_{\text{EMA}}^{(t-1)} - \bar{S}^{(t)}$$

3. **Consecutive Anomaly Counter:**
   Let $\delta$ be the permitted empirical degradation tolerance, and $k$ be the persistence window:
   $$C^{(t)} = \begin{cases} 
   C^{(t-1)} + 1 & \text{if } \Delta^{(t)} > \delta \\ 
   \max(0, C^{(t-1)} - 1) & \text{otherwise} 
   \end{cases}$$

4. **Automated State Rollback Condition:**
   $$\text{State}^{(t)} = \begin{cases} 
   \text{ROLLBACK}(t - k) & \text{if } C^{(t)} \ge k \\ 
   \text{ACCEPT}(t) & \text{otherwise} 
   \end{cases}$$

```
                ROLLBACK DECISION LOGIC FLOW
               ┌─────────────────────────────┐
               │ Receive Median Score S_t    │
               └──────────────┬──────────────┘
                              │
                              ▼
               ┌─────────────────────────────┐
               │ Is S_t < (EMA - δ)?         │
               └──────┬───────────────┬──────┘
                  No  │               │ Yes
                      ▼               ▼
         ┌───────────────────┐  ┌───────────────────┐
         │ C_t := max(0, C-1)│  │ C_t := C_(t-1) + 1│
         │ Accept Round t    │  └─────────┬─────────┘
         │ Finalize H_t      │            │
         └───────────────────┘            ▼
                                ┌───────────────────┐
                                │ Is C_t >= k?      │
                                └─────┬───────┬─────┘
                                  No  │       │ Yes
                                      ▼       ▼
                        ┌───────────────────┐ ┌───────────────────────────┐
                        │ Pending (Warning) │ │ EXECUTE ROLLBACK TO t-k   │
                        │ Wait for round t+1│ │ Invalidate states t-k to t│
                        └───────────────────┘ │ Slash contributing stakes │
                                              │ Emit Rollback Event       │
                                              └───────────────────────────┘
```

---

## 3. Solidity Smart Contract Specification (`ModelRegistry.sol`)

Below is the production-grade specification of the governance and rollback smart contract:

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title ModelRegistryAndRollback
 * @notice Governs Byzantine-robust FL checkpoints, validator consensus, and automated state rollback.
 */
contract ModelRegistryAndRollback {
    
    enum RoundStatus { UNINITIALIZED, CANDIDATE, FINALIZED, ROLLED_BACK }

    struct Checkpoint {
        uint256 round;
        bytes32 stateHash;       // SHA-256 digest of canonical weights
        string ipfsCID;          // Pointer to off-chain model weights
        uint256 medianScore;     // Scaled by 10000 (basis points)
        RoundStatus status;
        uint256 timestamp;
        address[] contributors;  // Addresses of hospitals that submitted updates
    }

    address public coordinator;
    uint256 public currentRound;
    uint256 public lastFinalizedRound;
    
    // Rollback Hyperparameters
    uint256 public deltaThreshold; // Permitted drop in basis points (e.g., 300 = 3%)
    uint256 public persistenceK;    // Consecutive rounds before rollback triggers (e.g., 2)
    uint256 public consecutiveDrops;
    uint256 public emaScore;        // Scaled by 10000
    uint256 public constant EMA_BETA = 85; // 0.85 smoothing factor
    
    mapping(uint256 => Checkpoint) public checkpoints;
    mapping(uint256 => mapping(address => uint256)) public validatorScores;
    mapping(uint256 => address[]) internal roundValidators;
    mapping(address => uint256) public clientStakes;
    mapping(address => bool) public isValidator;

    event CandidateRegistered(uint256 indexed round, bytes32 stateHash, string ipfsCID);
    event ScoreSubmitted(uint256 indexed round, address indexed validator, uint256 score);
    event RoundFinalized(uint256 indexed round, uint256 medianScore, bytes32 stateHash);
    event RollbackTriggered(uint256 indexed fromRound, uint256 indexed toRound, bytes32 restoredHash);
    event NodeSlashed(address indexed maliciousClient, uint256 slashedAmount);

    modifier onlyCoordinator() {
        require(msg.sender == coordinator, "Caller is not coordinator");
        _;
    }

    modifier onlyValidator() {
        require(isValidator[msg.sender], "Caller is not an authorized validator");
        _;
    }

    constructor(uint256 _deltaThreshold, uint256 _persistenceK) {
        coordinator = msg.sender;
        deltaThreshold = _deltaThreshold;
        persistenceK = _persistenceK;
        currentRound = 0;
        lastFinalizedRound = 0;
    }

    /**
     * @notice Registers a new round candidate model after proactive FLTrust filtering.
     */
    function registerCandidate(
        uint256 _round,
        bytes32 _stateHash,
        string calldata _ipfsCID,
        address[] calldata _contributors
    ) external onlyCoordinator {
        require(_round == currentRound + 1, "Invalid round sequence");
        currentRound = _round;

        checkpoints[_round] = Checkpoint({
            round: _round,
            stateHash: _stateHash,
            ipfsCID: _ipfsCID,
            medianScore: 0,
            status: RoundStatus.CANDIDATE,
            timestamp: block.timestamp,
            contributors: _contributors
        });

        emit CandidateRegistered(_round, _stateHash, _ipfsCID);
    }

    /**
     * @notice Validators submit their local held-out validation score.
     */
    function submitValidationScore(uint256 _round, uint256 _score) external onlyValidator {
        require(checkpoints[_round].status == RoundStatus.CANDIDATE, "Round not in candidate state");
        require(validatorScores[_round][msg.sender] == 0, "Score already submitted");

        validatorScores[_round][msg.sender] = _score;
        roundValidators[_round].push(msg.sender);

        emit ScoreSubmitted(_round, msg.sender, _score);
    }

    /**
     * @notice Evaluates submitted scores, updates EMA, and triggers finalization or rollback.
     */
    function evaluateRoundConsensus(uint256 _round) external onlyCoordinator {
        require(checkpoints[_round].status == RoundStatus.CANDIDATE, "Invalid state");
        uint256 numScores = roundValidators[_round].length;
        require(numScores >= 3, "Insufficient validator quorum");

        // Extract and sort scores to compute median
        uint256[] memory scores = new uint256[](numScores);
        for (uint256 i = 0; i < numScores; i++) {
            scores[i] = validatorScores[_round][roundValidators[_round][i]];
        }
        _sort(scores);
        uint256 median = scores[numScores / 2];
        checkpoints[_round].medianScore = median;

        // Initialize EMA on first round
        if (emaScore == 0) {
            emaScore = median;
            checkpoints[_round].status = RoundStatus.FINALIZED;
            lastFinalizedRound = _round;
            emit RoundFinalized(_round, median, checkpoints[_round].stateHash);
            return;
        }

        // Check degradation against EMA
        if (median + deltaThreshold < emaScore) {
            consecutiveDrops += 1;
        } else {
            if (consecutiveDrops > 0) consecutiveDrops -= 1;
            // Update EMA on healthy rounds
            emaScore = (EMA_BETA * emaScore + (100 - EMA_BETA) * median) / 100;
        }

        // Rollback check
        if (consecutiveDrops >= persistenceK) {
            _executeRollback(_round);
        } else {
            checkpoints[_round].status = RoundStatus.FINALIZED;
            lastFinalizedRound = _round;
            emit RoundFinalized(_round, median, checkpoints[_round].stateHash);
        }
    }

    /**
     * @dev Internal rollback function executing state reversion and slashing.
     */
    function _executeRollback(uint256 _corruptedRound) internal {
        uint256 targetRound = _corruptedRound >= persistenceK ? _corruptedRound - persistenceK : 0;
        bytes32 targetHash = checkpoints[targetRound].stateHash;

        // Slash contributors of corrupted rounds
        for (uint256 r = targetRound + 1; r <= _corruptedRound; r++) {
            checkpoints[r].status = RoundStatus.ROLLED_BACK;
            address[] memory corruptClients = checkpoints[r].contributors;
            for (uint256 j = 0; j < corruptClients.length; j++) {
                uint256 stake = clientStakes[corruptClients[j]];
                if (stake > 0) {
                    clientStakes[corruptClients[j]] = 0;
                    emit NodeSlashed(corruptClients[j], stake);
                }
            }
        }

        // Reset state
        currentRound = targetRound;
        lastFinalizedRound = targetRound;
        consecutiveDrops = 0;
        emaScore = checkpoints[targetRound].medianScore;

        emit RollbackTriggered(_corruptedRound, targetRound, targetHash);
    }

    function _sort(uint256[] memory arr) internal pure {
        uint256 l = arr.length;
        for (uint256 i = 0; i < l; i++) {
            for (uint256 j = i + 1; j < l; j++) {
                if (arr[i] > arr[j]) {
                    uint256 temp = arr[i];
                    arr[i] = arr[j];
                    arr[j] = temp;
                }
            }
        }
    }
}
```

---

## 4. Threat Model & Security Guarantees

### 4.1 Attacker Capabilities & Assumptions
1. **Byzantine Client Fraction ($\alpha$):** We assume the fraction of malicious hospitals is bounded by $\alpha \le 0.40$ (up to 40% compromised nodes).
2. **Attacker Knowledge:**
   - *Black-Box:* Attacker knows only their local model and gradients.
   - *White-Box / Adaptive:* Attacker knows the FLTrust aggregation formula and cosine similarity threshold $\tau$, actively attempting to craft stealth poison updates that stay above $\tau$ while sabotaging cancer detection sensitivity over time.
3. **Validator Committee Security:** We assume at least $50\% + 1$ of the validator hospitals in the committee are honest and maintain uncorrupted validation datasets.

### 4.2 Mathematical Theorem: Byzantine Recovery Bound
> **Theorem 1 (Recovery Invariant):** *Let the global model undergo an adaptive evasion attack that escapes the proactive cosine filter at rounds $t \in [T_0, T_0 + k]$. If the median validation score degradation over $k$ rounds exceeds tolerance $\delta$, the system executes a state rollback reverting to checkpoint $W^{(T_0 - 1)}$ with probability:*
> $$P(\text{Rollback}) \ge 1 - \sum_{j=\lceil M/2 \rceil}^{M} \binom{M}{j} \alpha_{val}^j (1 - \alpha_{val})^{M - j}$$
> *where $\alpha_{val}$ is the malicious fraction among validators. For $M = 5$ validators and $\alpha_{val} = 0.2$, $P(\text{Rollback}) \ge 0.942$.*

*Proof Sketch:* By the order statistics of median estimators, the median of $M$ independent validator assessments is dominated by honest observations whenever the number of compromised validators $j < \lceil M/2 \rceil$. Because honest validators evaluate true clinical sensitivity on uncorrupted held-out pathology scans, empirical degradation $\Delta^{(t)} > \delta$ is deterministically registered, incrementing counter $C^{(t)}$ to $k$ and triggering the smart contract state reversion to $H^{(T_0 - 1)}$.
