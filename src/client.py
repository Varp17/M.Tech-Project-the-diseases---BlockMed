"""
Hospital Client Node Implementation
Represents an individual hospital node in the federated network.
Handles local training on private oncology data and submits model updates.
"""

import numpy as np
from typing import Dict, Tuple, Optional
from src.models import NumPyOncologyClassifier
from src.attacks import (
    LabelFlippingAttack,
    SignFlippingAttack,
    AdditiveGaussianNoiseAttack,
    NeurotoxinStealthBackdoor
)

class HospitalClientNode:
    """
    Participating oncology center in the Federated Learning network.
    Has private non-IID patient data and an associated scanner profile.
    """
    def __init__(
        self,
        hospital_id: int,
        X_train: np.ndarray,
        Y_train: np.ndarray,
        input_dim: int = 64,
        hidden_dim: int = 32,
        lr: float = 0.05,
        is_malicious: bool = False,
        attack_type: Optional[str] = None,
        seed: int = 42
    ):
        self.hospital_id = hospital_id
        self.X_train = X_train
        self.Y_train = Y_train
        self.model = NumPyOncologyClassifier(input_dim=input_dim, hidden_dim=hidden_dim, lr=lr, seed=seed + hospital_id)
        self.is_malicious = is_malicious
        self.attack_type = attack_type  # 'label_flip', 'sign_flip', 'noise', 'neurotoxin'
        self.stake = 100.0
        self.quarantine_rounds = 0

    def sync_global_weights(self, global_weights: Dict[str, np.ndarray]):
        """Synchronizes local model weights with the global consensus model."""
        self.model.set_weights(global_weights)

    def train_round(self, epochs: int = 5, batch_size: int = 32) -> Dict[str, np.ndarray]:
        """
        Executes local training and returns parameter delta.
        Applies attack perturbation if the client is compromised.
        """
        if self.quarantine_rounds > 0:
            # Hospital is currently quarantined; cannot contribute
            self.quarantine_rounds -= 1
            return {k: np.zeros_like(v) for k, v in self.model.weights.items()}

        X_local = self.X_train.copy()
        Y_local = self.Y_train.copy()

        # 1. Data-poisoning attack (Label Flipping)
        if self.is_malicious and self.attack_type == "label_flip":
            attacker = LabelFlippingAttack(source_class=0, target_class=1)
            Y_local = attacker.poison_batch(Y_local)

        # Train local model
        clean_delta = self.model.train_epoch(X_local, Y_local, epochs=epochs, batch_size=batch_size)

        # 2. Model-poisoning attacks
        if self.is_malicious:
            if self.attack_type == "sign_flip":
                attacker = SignFlippingAttack(scaling_factor=2.0)
                return attacker.craft_poisoned_update(clean_delta)
            elif self.attack_type == "noise":
                attacker = AdditiveGaussianNoiseAttack(std_dev=0.4, rng=self.model.rng)
                return attacker.craft_poisoned_update(clean_delta)
            elif self.attack_type == "neurotoxin":
                attacker = NeurotoxinStealthBackdoor(sparsity_percentile=30.0, poison_scale=1.5, rng=self.model.rng)
                return attacker.craft_poisoned_update(clean_delta)

        return clean_delta

    def penalize_stake(self, penalty: float, quarantine_duration: int = 5):
        self.stake = max(0.0, self.stake - max(0.0, float(penalty)))
        if quarantine_duration > 0:
            self.quarantine_rounds = quarantine_duration
