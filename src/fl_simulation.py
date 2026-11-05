"""
End-to-End Self-Healing Federated Learning Simulation Engine
Simulates multi-hospital oncology FL under adversarial poisoning attacks,
comparing:
1. Standard FedAvg (No defense)
2. Proactive FLTrust (No rollback recovery)
3. Proposed Gen-4 Framework: FLTrust + Multi-Validator Rollback & Quarantine
"""

import numpy as np
from typing import Dict, List, Tuple
from src.dataset import OncologyHospitalDataset
from src.models import NumPyOncologyClassifier
from src.client import HospitalClientNode
from src.defenses import FLTrustAggregator, DynamicSlashingCalculator
from src.validator import DecentralizedValidatorCommittee
from src.checkpoint import CheckpointManager

def run_federated_simulation(
    num_rounds: int = 15,
    num_hospitals: int = 10,
    byzantine_ratio: float = 0.3,
    attack_type: str = "sign_flip",
    attack_start_round: int = 6,
    defense_mode: str = "proposed",  # 'fedavg', 'fltrust_only', 'proposed'
    seed: int = 42
) -> Dict[str, List[float]]:
    """
    Executes a complete federated learning simulation across multi-center oncology nodes.
    Returns: Dict of metrics per round (accuracy, f1_score, slashed_stake, rollbacks).
    """
    print(f"\n================================================================================")
    print(f"RUNNING FL SIMULATION: Mode={defense_mode.upper()} | Attack={attack_type} | Byzantine={int(byzantine_ratio*100)}%")
    print(f"================================================================================")

    np.random.seed(seed)
    dataset = OncologyHospitalDataset(num_hospitals=num_hospitals, samples_per_hospital=200, seed=seed)
    root_X, root_Y = dataset.get_server_root_data()

    num_malicious = int(num_hospitals * byzantine_ratio)
    clients: List[HospitalClientNode] = []

    for i in range(num_hospitals):
        x_tr, y_tr = dataset.get_hospital_data(i)
        is_mal = (i < num_malicious)
        client = HospitalClientNode(
            hospital_id=i,
            X_train=x_tr,
            Y_train=y_tr,
            is_malicious=is_mal,
            attack_type=attack_type if is_mal else None
        )
        clients.append(client)

    # Server Global Model
    global_model = NumPyOncologyClassifier(seed=seed)
    server_root_model = NumPyOncologyClassifier(seed=seed)

    # Validators (Centers 6, 7, 8, 9 act as rotating committee)
    val_datasets = {i: dataset.get_hospital_data(i) for i in range(num_hospitals - 4, num_hospitals)}
    validator_committee = DecentralizedValidatorCommittee(val_datasets, rollback_threshold=0.07)
    checkpoint_mgr = CheckpointManager(checkpoint_dir="./checkpoints_sim")
    fltrust = FLTrustAggregator()
    slasher = DynamicSlashingCalculator()

    # Metrics history
    history = {
        "round": [],
        "accuracy": [],
        "f1_score": [],
        "loss": [],
        "rollbacks_executed": [],
        "cumulative_slashed_stake": []
    }

    cumulative_slashed = 0.0

    # Save initial genesis checkpoint
    genesis_cp = checkpoint_mgr.save_checkpoint(0, global_model.weights, {"mode": "genesis"})
    checkpoint_mgr.certify_checkpoint(genesis_cp.state_hash)

    for r in range(1, num_rounds + 1):
        # 1. Distribute current global weights to all hospitals
        for c in clients:
            c.sync_global_weights(global_model.weights)

        # 2. Local Training
        client_updates = []
        for c in clients:
            # Enable attack starting at specified round
            if c.is_malicious:
                c.attack_type = attack_type if r >= attack_start_round else None
            u = c.train_round(epochs=3, batch_size=32)
            client_updates.append(u)

        # 3. Aggregation depending on defense mode
        rollback_occurred = 0

        if defense_mode == "fedavg":
            # Simple average
            aggregated_update = {k: np.zeros_like(v) for k, v in global_model.weights.items()}
            for u in client_updates:
                for k in aggregated_update:
                    aggregated_update[k] += u[k] / len(client_updates)
            global_model.apply_update(aggregated_update)

        elif defense_mode == "fltrust_only":
            # Proactive FLTrust only (no rollback)
            server_root_model.weights = {k: v.copy() for k, v in global_model.weights.items()}
            g0 = server_root_model.train_epoch(root_X, root_Y, epochs=2, batch_size=32)
            aggregated_update, trust_scores = fltrust.aggregate(client_updates, g0)
            global_model.apply_update(aggregated_update)

        elif defense_mode == "proposed":
            # Proposed: FLTrust + State Machine Checkpoint + Committee Consensus Rollback
            server_root_model.weights = {k: v.copy() for k, v in global_model.weights.items()}
            g0 = server_root_model.train_epoch(root_X, root_Y, epochs=2, batch_size=32)
            aggregated_update, trust_scores = fltrust.aggregate(client_updates, g0)

            # Apply candidate update
            candidate_weights = {k: global_model.weights[k] + aggregated_update[k] for k in global_model.weights}

            # Validator Committee Evaluation
            med_acc, med_f1, med_loss = validator_committee.evaluate_candidate(candidate_weights)
            should_rollback, reason = validator_committee.check_rollback_trigger(med_acc)

            if should_rollback:
                print(f"  [!] ROUND {r:02d}: STATE ROLLBACK TRIGGERED! Reason: {reason}")
                clean_cp = checkpoint_mgr.rollback_to_latest_verified()
                if clean_cp:
                    global_model.weights = {k: v.copy() for k, v in clean_cp.state_dict.items()}
                    print(f"      Successfully reverted to Certified Checkpoint Round {clean_cp.round_num}")
                rollback_occurred = 1

                # Slashing & Quarantine
                for idx, c in enumerate(clients):
                    if c.is_malicious:
                        c.penalize_stake(penalty=40.0, quarantine_duration=3)
                        cumulative_slashed += 40.0
                        print(f"      Hospital {c.hospital_id} slashed 40.0 stake & quarantined for 3 rounds.")
            else:
                # Accept candidate update and create verified checkpoint
                global_model.weights = candidate_weights
                cp = checkpoint_mgr.save_checkpoint(r, global_model.weights, {"acc": med_acc})
                checkpoint_mgr.certify_checkpoint(cp.state_hash)

        # Evaluate performance on root/global test set
        eval_metrics = global_model.evaluate(root_X, root_Y)
        acc = eval_metrics["accuracy"]
        f1 = eval_metrics["f1_score"]

        history["round"].append(r)
        history["accuracy"].append(acc)
        history["f1_score"].append(f1)
        history["rollbacks_executed"].append(rollback_occurred)
        history["cumulative_slashed_stake"].append(cumulative_slashed)

        status_flag = "[ROLLED BACK]" if rollback_occurred else "[ACCEPTED]"
        print(f"Round {r:02d} | Accuracy: {acc*100:.2f}% | F1: {f1:.3f} | Slashed: {cumulative_slashed:.1f} {status_flag}")

    return history
