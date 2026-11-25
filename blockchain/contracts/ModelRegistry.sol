// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @notice Permissioned research checkpoint registry. Validator metrics are
 * assertions signed by their senders; this contract does not verify ML accuracy.
 * The supplied tooling deploys only to a disposable local development chain.
 * Never put patient data, identifiers, or model weights on this public ledger.
 */
contract ModelRegistry {
    address public immutable owner;
    uint256 public constant MIN_STAKE = 1 ether;
    uint256 public constant DEGRADATION_THRESHOLD = 800;
    uint256 public constant MAX_VALIDATORS = 31;
    uint256 public constant MAX_QUARANTINE_ROUNDS = 10000;

    enum CheckpointStatus { Candidate, Verified, Quarantined, RolledBack }
    struct Checkpoint {
        uint256 roundNum;
        bytes32 stateHash;
        string ipfsCid;
        uint256 timestamp;
        uint256 medianAccuracy;
        CheckpointStatus status;
        bool exists;
        uint256 parentVerifiedRound;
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
    mapping(uint256 => mapping(address => bool)) public hasVoted;
    mapping(uint256 => mapping(address => bool)) public eligibleValidators;
    mapping(uint256 => address[]) public roundValidators;
    mapping(uint256 => uint256) public roundCommitteeSize;
    mapping(uint256 => uint256) public roundQuorum;
    address[] private validators;
    uint256 public currentRound;
    uint256 public latestVerifiedRound;
    uint256 public bestCertifiedAccuracy;
    bool private withdrawing;

    event HospitalRegistered(address indexed hospital, uint256 stake);
    event ValidatorAssigned(address indexed hospital, bool enabled);
    event CheckpointSubmitted(uint256 indexed roundNum, bytes32 stateHash, string ipfsCid);
    event ValidatorMetricSubmitted(uint256 indexed roundNum, address indexed validator, uint256 accuracy);
    event CheckpointCertified(uint256 indexed roundNum, uint256 medianAccuracy);
    event StateRollbackExecuted(uint256 fromRound, uint256 toRound, string reason);
    event HospitalSlashed(address indexed hospital, uint256 penalty);
    event QuarantineReleased(address indexed hospital);
    event StakeWithdrawn(address indexed hospital, uint256 amount);
    event RoundCancelled(uint256 indexed roundNum);

    modifier onlyOwner() {
        require(msg.sender == owner, "Only registry owner");
        _;
    }
    modifier betweenRounds() {
        require(currentRound == 0 || checkpoints[currentRound].status != CheckpointStatus.Candidate, "Round still open");
        _;
    }
    constructor() { owner = msg.sender; }

    // Compatibility parameter cannot grant validator privileges.
    function registerHospital(bool requestValidator) external payable betweenRounds {
        require(!requestValidator, "Owner assigns validator role");
        require(msg.value >= MIN_STAKE, "Insufficient collateral stake");
        require(hospitals[msg.sender].nodeAddress == address(0), "Hospital already registered");
        hospitals[msg.sender] = HospitalNode(msg.sender, msg.value, false, false, 0);
        emit HospitalRegistered(msg.sender, msg.value);
    }

    function setValidator(address hospital, bool enabled) external onlyOwner betweenRounds {
        HospitalNode storage node = hospitals[hospital];
        require(node.nodeAddress != address(0), "Unknown hospital");
        require(node.isValidator != enabled, "Role already set");
        if (enabled) {
            require(node.stake >= MIN_STAKE && !node.isQuarantined, "Hospital not eligible");
            require(validators.length < MAX_VALIDATORS, "Validator bound reached");
            validators.push(hospital);
        } else {
            for (uint256 i = 0; i < validators.length; i++) {
                if (validators[i] == hospital) {
                    validators[i] = validators[validators.length - 1];
                    validators.pop();
                    break;
                }
            }
        }
        node.isValidator = enabled;
        emit ValidatorAssigned(hospital, enabled);
    }

    function validatorCount() external view returns (uint256) { return validators.length; }
    function voteCount(uint256 roundNum) external view returns (uint256) { return roundValidators[roundNum].length; }

    function submitCandidateCheckpoint(uint256 roundNum, bytes32 stateHash, string calldata artifactUri)
        external onlyOwner betweenRounds {
        require(roundNum == currentRound + 1, "Invalid sequential round");
        require(stateHash != bytes32(0), "Empty state hash");
        require(bytes(artifactUri).length > 0 && bytes(artifactUri).length <= 512, "Invalid artifact URI");
        uint256 members;
        for (uint256 i = 0; i < validators.length; i++) {
            HospitalNode storage node = hospitals[validators[i]];
            if (node.stake >= MIN_STAKE && (!node.isQuarantined || roundNum > node.quarantineUntilRound)) {
                eligibleValidators[roundNum][validators[i]] = true;
                members++;
            }
        }
        require(members >= 3, "Insufficient eligible committee");
        roundCommitteeSize[roundNum] = members;
        // >2/3 unique members, with a bounded committee snapshotted at submission.
        roundQuorum[roundNum] = (2 * members) / 3 + 1;
        currentRound = roundNum;
        checkpoints[roundNum] = Checkpoint(roundNum, stateHash, artifactUri, block.timestamp,
                                           0, CheckpointStatus.Candidate, true, latestVerifiedRound);
        emit CheckpointSubmitted(roundNum, stateHash, artifactUri);
    }

    function submitValidatorMetric(uint256 roundNum, uint256 accuracy) external {
        Checkpoint storage cp = checkpoints[roundNum];
        require(cp.exists && roundNum == currentRound, "Unknown or inactive round");
        require(cp.status == CheckpointStatus.Candidate, "Checkpoint not candidate");
        require(eligibleValidators[roundNum][msg.sender], "Not in round committee");
        require(!hasVoted[roundNum][msg.sender], "Validator already voted");
        require(accuracy <= 10000, "Accuracy outside basis points");
        hasVoted[roundNum][msg.sender] = true;
        validatorAccuracies[roundNum][msg.sender] = accuracy;
        roundValidators[roundNum].push(msg.sender);
        emit ValidatorMetricSubmitted(roundNum, msg.sender, accuracy);
    }

    function finalizeRoundConsensus(uint256 roundNum) external onlyOwner {
        Checkpoint storage cp = checkpoints[roundNum];
        require(cp.exists && roundNum == currentRound, "Unknown or inactive round");
        require(cp.status == CheckpointStatus.Candidate, "Round already finalized");
        address[] storage voters = roundValidators[roundNum];
        require(voters.length >= roundQuorum[roundNum], "Insufficient unique quorum");
        uint256[] memory scores = new uint256[](voters.length);
        for (uint256 i = 0; i < voters.length; i++) scores[i] = validatorAccuracies[roundNum][voters[i]];
        for (uint256 i = 1; i < scores.length; i++) {
            uint256 value = scores[i];
            uint256 j = i;
            while (j > 0 && scores[j - 1] > value) {
                scores[j] = scores[j - 1];
                j--;
            }
            scores[j] = value;
        }
        uint256 medianScore = scores.length % 2 == 1 ? scores[scores.length / 2]
            : (scores[scores.length / 2 - 1] + scores[scores.length / 2]) / 2;
        cp.medianAccuracy = medianScore;
        if (bestCertifiedAccuracy > 0 && medianScore + DEGRADATION_THRESHOLD < bestCertifiedAccuracy) {
            cp.status = CheckpointStatus.RolledBack;
            emit StateRollbackExecuted(roundNum, latestVerifiedRound, "Asserted median degraded beyond threshold");
        } else {
            cp.status = CheckpointStatus.Verified;
            latestVerifiedRound = roundNum;
            if (medianScore > bestCertifiedAccuracy) bestCertifiedAccuracy = medianScore;
            emit CheckpointCertified(roundNum, medianScore);
        }
    }

    // An unavailable committee must not indefinitely lock local research state
    // or stakeholder withdrawals. Cancellation never certifies the checkpoint.
    function cancelRound(uint256 roundNum) external onlyOwner {
        Checkpoint storage cp = checkpoints[roundNum];
        require(cp.exists && roundNum == currentRound, "Unknown or inactive round");
        require(cp.status == CheckpointStatus.Candidate, "Round already finalized");
        cp.status = CheckpointStatus.Quarantined;
        emit RoundCancelled(roundNum);
    }

    // Attribution is an explicit owner decision. Consensus scores alone do not
    // prove that a particular hospital poisoned a model.
    function slashMaliciousHospital(address hospital, uint256 penalty, uint256 quarantineRounds)
        external onlyOwner betweenRounds {
        HospitalNode storage node = hospitals[hospital];
        require(node.nodeAddress != address(0), "Unknown hospital");
        require(penalty > 0 && penalty <= node.stake, "Invalid penalty");
        require(quarantineRounds > 0 && quarantineRounds <= MAX_QUARANTINE_ROUNDS, "Invalid quarantine");
        node.stake -= penalty;
        node.isQuarantined = true;
        node.quarantineUntilRound = currentRound + quarantineRounds;
        emit HospitalSlashed(hospital, penalty);
    }

    function releaseQuarantine(address hospital) external onlyOwner betweenRounds {
        HospitalNode storage node = hospitals[hospital];
        require(node.nodeAddress != address(0) && node.isQuarantined, "Hospital not quarantined");
        node.isQuarantined = false;
        node.quarantineUntilRound = 0;
        emit QuarantineReleased(hospital);
    }

    function withdrawStake() external betweenRounds {
        HospitalNode storage node = hospitals[msg.sender];
        require(!withdrawing && node.nodeAddress != address(0), "Withdrawal unavailable");
        require(!node.isValidator && !node.isQuarantined, "Active or quarantined node");
        uint256 amount = node.stake;
        require(amount > 0, "No stake");
        node.stake = 0;
        withdrawing = true;
        (bool paid,) = payable(msg.sender).call{value: amount}("");
        require(paid, "Withdrawal failed");
        withdrawing = false;
        emit StakeWithdrawn(msg.sender, amount);
    }
}
