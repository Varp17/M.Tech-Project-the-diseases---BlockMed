// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title ModelRegistry
 * @dev Autonomous Blockchain Governance & Self-Healing State Machine for Federated Oncology.
 * Implements checkpoint anchoring, validator consensus, and automated state rollback.
 */
contract ModelRegistry {
    address public owner;
    uint256 public constant MIN_STAKE = 1 ether;
    uint256 public constant DEGRADATION_THRESHOLD = 800; // 8.00% in basis points (10000 = 100%)

    enum CheckpointStatus { Candidate, Verified, Quarantined, RolledBack }

    struct Checkpoint {
        uint256 roundNum;
        bytes32 stateHash;       // SHA-256 of model parameters
        string ipfsCid;          // Content address of model artifact
        uint256 timestamp;
        uint256 medianAccuracy;  // Scaled by 10000 (e.g. 8500 = 85.00%)
        CheckpointStatus status;
    }

    struct HospitalNode {
        address nodeAddress;
        uint256 stake;
        bool isValidator;
        bool isQuarantined;
        uint256 quarantineUntilRound;
    }

    mapping(address => HospitalNode) public hospitals;
    mapping(uint256 => Checkpoint) public checkpoints;
    mapping(uint256 => mapping(address => uint256)) public validatorAccuracies;
    mapping(uint256 => address[]) public roundValidators;

    uint256 public currentRound;
    uint256 public latestVerifiedRound;
    uint256 public bestCertifiedAccuracy;

    event HospitalRegistered(address indexed hospital, uint256 stake, bool isValidator);
    event CheckpointSubmitted(uint256 indexed roundNum, bytes32 stateHash, string ipfsCid);
    event ValidatorMetricSubmitted(uint256 indexed roundNum, address indexed validator, uint256 accuracy);
    event CheckpointCertified(uint256 indexed roundNum, uint256 medianAccuracy);
    event StateRollbackExecuted(uint256 fromRound, uint256 toRound, string reason);
    event HospitalSlashed(address indexed hospital, uint256 penalty);

    modifier onlyOwner() {
        require(msg.sender == owner, "Only registry owner can execute");
        _;
    }

    constructor() {
        owner = msg.sender;
        currentRound = 0;
        latestVerifiedRound = 0;
        bestCertifiedAccuracy = 0;
    }

    /**
     * @notice Registers a hospital node with collateral stake.
     */
    function registerHospital(bool _isValidator) external payable {
        require(msg.value >= MIN_STAKE, "Insufficient collateral stake");
        require(hospitals[msg.sender].nodeAddress == address(0), "Hospital already registered");

        hospitals[msg.sender] = HospitalNode({
            nodeAddress: msg.sender,
            stake: msg.value,
            isValidator: _isValidator,
            isQuarantined: false,
            quarantineUntilRound: 0
        });

        emit HospitalRegistered(msg.sender, msg.value, _isValidator);
    }

    /**
     * @notice Aggregator anchors a new candidate checkpoint state.
     */
    function submitCandidateCheckpoint(
        uint256 _roundNum,
        bytes32 _stateHash,
        string calldata _ipfsCid
    ) external onlyOwner {
        require(_roundNum == currentRound + 1, "Invalid sequential round");
        currentRound = _roundNum;

        checkpoints[_roundNum] = Checkpoint({
            roundNum: _roundNum,
            stateHash: _stateHash,
            ipfsCid: _ipfsCid,
            timestamp: block.timestamp,
            medianAccuracy: 0,
            status: CheckpointStatus.Candidate
        });

        emit CheckpointSubmitted(_roundNum, _stateHash, _ipfsCid);
    }

    /**
     * @notice Authorized validator hospitals submit signed local validation performance.
     */
    function submitValidatorMetric(uint256 _roundNum, uint256 _accuracy) external {
        require(hospitals[msg.sender].isValidator, "Only validators can submit metrics");
        require(!hospitals[msg.sender].isQuarantined, "Validator is quarantined");
        require(checkpoints[_roundNum].status == CheckpointStatus.Candidate, "Checkpoint not in candidate phase");

        validatorAccuracies[_roundNum][msg.sender] = _accuracy;
        roundValidators[_roundNum].push(msg.sender);

        emit ValidatorMetricSubmitted(_roundNum, msg.sender, _accuracy);
    }

    /**
     * @notice Evaluates Byzantine-resilient median and certifies or triggers rollback.
     */
    function finalizeRoundConsensus(uint256 _roundNum) external onlyOwner {
        Checkpoint storage cp = checkpoints[_roundNum];
        require(cp.status == CheckpointStatus.Candidate, "Round already finalized");

        address[] memory valList = roundValidators[_roundNum];
        require(valList.length >= 3, "Insufficient validator quorum");

        // Copy accuracies into memory array
        uint256[] memory scores = new uint256[](valList.length);
        for (uint256 i = 0; i < valList.length; i++) {
            scores[i] = validatorAccuracies[_roundNum][valList[i]];
        }

        // Insertion sort to compute median
        for (uint256 i = 1; i < scores.length; i++) {
            uint256 key = scores[i];
            int256 j = int256(i) - 1;
            while (j >= 0 && scores[uint256(j)] > key) {
                scores[uint256(j + 1)] = scores[uint256(j)];
                j--;
            }
            scores[uint256(j + 1)] = key;
        }

        uint256 medianScore = scores[scores.length / 2];
        cp.medianAccuracy = medianScore;

        // Check for degradation trigger
        if (bestCertifiedAccuracy > 0 && medianScore + DEGRADATION_THRESHOLD < bestCertifiedAccuracy) {
            // Trigger Rollback
            cp.status = CheckpointStatus.RolledBack;
            emit StateRollbackExecuted(_roundNum, latestVerifiedRound, "Median accuracy degraded beyond threshold");
        } else {
            // Certify checkpoint
            cp.status = CheckpointStatus.Verified;
            latestVerifiedRound = _roundNum;
            if (medianScore > bestCertifiedAccuracy) {
                bestCertifiedAccuracy = medianScore;
            }
            emit CheckpointCertified(_roundNum, medianScore);
        }
    }

    /**
     * @notice Slashes malicious or poisoned node stake and enforces quarantine.
     */
    function slashMaliciousHospital(address _hospital, uint256 _penalty, uint256 _quarantineRounds) external onlyOwner {
        HospitalNode storage node = hospitals[_hospital];
        require(node.stake >= _penalty, "Penalty exceeds available stake");

        node.stake -= _penalty;
        node.isQuarantined = true;
        node.quarantineUntilRound = currentRound + _quarantineRounds;

        emit HospitalSlashed(_hospital, _penalty);
    }
}
