"""Reproducible synthetic FL comparisons with disjoint evaluation splits.

Attackers modify only their submitted updates. The server never damages a
candidate to force a rollback. This is a local numerical simulation, not a
clinical benchmark or a deployed blockchain system.
"""
from tempfile import TemporaryDirectory
from typing import Any, Dict, List
import numpy as np
from src.dataset import OncologyHospitalDataset
from src.models import NumPyOncologyClassifier
from src.client import HospitalClientNode
from src.defenses import FLTrustAggregator
from src.validator import DecentralizedValidatorCommittee
from src.checkpoint import CheckpointManager


def run_federated_simulation(
    num_rounds: int = 15,
    num_hospitals: int = 10,
    byzantine_ratio: float = 0.3,
    attack_type: str = "sign_flip",
    attack_start_round: int = 6,
    defense_mode: str = "proposed",
    seed: int = 42,
    warm_start_epochs: int = 30,
) -> Dict[str, Any]:
    """Compare synthetic optimization under a declared attack and defense.

    All modes share the same reference-only warm start. Committee acceptance
    uses hospital validation draws, while reported metrics use an independent
    400-example monitoring draw. That draw must not be used to tune parameters.
    """
    if num_rounds < 1 or num_hospitals < 1 or not 0 <= byzantine_ratio <= 1 or attack_start_round < 1:
        raise ValueError("Invalid simulation sizes, Byzantine ratio or attack start round")
    if warm_start_epochs < 0:
        raise ValueError("warm_start_epochs must be non-negative")
    if defense_mode not in {"fedavg", "fltrust_only", "proposed"}:
        raise ValueError("Unknown defense mode")
    if attack_type not in {"sign_flip", "label_flip", "noise", "neurotoxin"}:
        raise ValueError("Unknown attack type")
    dataset = OncologyHospitalDataset(num_hospitals=num_hospitals, samples_per_hospital=200, seed=seed)
    root_X, root_Y = dataset.get_server_root_data()
    evaluation_X, evaluation_Y = dataset.get_server_evaluation_data()
    num_malicious = int(num_hospitals * byzantine_ratio)
    clients: List[HospitalClientNode] = []
    for hospital in range(num_hospitals):
        X, Y = dataset.get_hospital_data(hospital)
        clients.append(HospitalClientNode(hospital, X, Y, is_malicious=hospital < num_malicious,
                                          attack_type=attack_type if hospital < num_malicious else None, seed=seed))
    global_model = NumPyOncologyClassifier(seed=seed)
    if warm_start_epochs:
        global_model.train_epoch(root_X, root_Y, epochs=warm_start_epochs)
    server_root_model = NumPyOncologyClassifier(seed=seed)
    validators = {i: dataset.get_hospital_validation_data(i) for i in range(max(0, num_hospitals - 4), num_hospitals)}
    committee = DecentralizedValidatorCommittee(validators, rollback_threshold=0.07)
    baseline, _, _ = committee.evaluate_candidate(global_model.weights)
    committee.check_rollback_trigger(baseline)
    fltrust = FLTrustAggregator()
    history = {
        "round": [], "accuracy": [], "f1_score": [], "loss": [], "rollbacks_executed": [],
        "cumulative_slashed_stake": [], "evaluation_metrics": [], "validator_accuracy": [],
        "data_source": "synthetic_gaussian_features", "clinical_use": False,
        "configuration": {"seed": seed, "num_hospitals": num_hospitals, "byzantine_ratio": byzantine_ratio,
                          "attack_type": attack_type, "attack_start_round": attack_start_round,
                          "defense_mode": defense_mode, "warm_start_epochs": warm_start_epochs},
        "split_provenance": {"hospital_train_each": 200, "hospital_validation_each": 80,
                             "server_reference_train": 80, "independent_monitor": len(evaluation_Y),
                             "validation_used_for_acceptance": True, "monitor_used_for_training": False},
        "attribution_policy": "A rejected aggregate does not identify a guilty client. No oracle-based slashing is performed.",
    }
    # Each run has a fresh lineage and cannot reuse checkpoints from a previous
    # defense/seed or mutate the running application's checkpoint directory.
    with TemporaryDirectory(prefix="blockmed-benchmark-") as checkpoint_directory:
        checkpoints = CheckpointManager(checkpoint_dir=checkpoint_directory)
        genesis = checkpoints.save_checkpoint(0, global_model.weights, {"mode": "synthetic_genesis"})
        checkpoints.certify_checkpoint(genesis.state_hash)
        for round_number in range(1, num_rounds + 1):
            updates = []
            active_clients = []
            for client in clients:
                client.sync_global_weights(global_model.weights)
                if client.quarantine_rounds > 0:
                    client.quarantine_rounds -= 1
                    continue
                if client.is_malicious:
                    client.attack_type = attack_type if round_number >= attack_start_round else None
                updates.append(client.train_round(epochs=3, batch_size=32))
                active_clients.append(client)
            if defense_mode == "fedavg":
                total_samples = sum(len(client.Y_train) for client in active_clients)
                aggregate = {key: sum(update[key] * len(client.Y_train) / total_samples
                                      for update, client in zip(updates, active_clients))
                             for key in global_model.weights}
            else:
                server_root_model.set_weights(global_model.weights)
                reference = server_root_model.train_epoch(root_X, root_Y, epochs=2, batch_size=32)
                aggregate, trust_scores = fltrust.aggregate(updates, reference)
            candidate = {key: value + aggregate[key] for key, value in global_model.weights.items()}
            median_accuracy, _, _ = committee.evaluate_candidate(candidate)
            rollback = False
            if defense_mode == "proposed":
                rollback, reason = committee.check_rollback_trigger(median_accuracy)
            if rollback:
                clean = checkpoints.rollback_to_latest_verified()
                global_model.set_weights(clean.state_dict)
            else:
                global_model.set_weights(candidate)
                if defense_mode == "proposed":
                    record = checkpoints.save_checkpoint(round_number, global_model.weights, {"validation_accuracy": median_accuracy})
                    checkpoints.certify_checkpoint(record.state_hash)
            metrics = global_model.evaluate(evaluation_X, evaluation_Y)
            history["round"].append(round_number)
            history["accuracy"].append(metrics["accuracy"])
            history["f1_score"].append(metrics["f1_score"])
            history["loss"].append(metrics["log_loss"])
            history["rollbacks_executed"].append(int(rollback))
            history["cumulative_slashed_stake"].append(0.0)
            history["evaluation_metrics"].append(metrics)
            history["validator_accuracy"].append(median_accuracy)
    return history
