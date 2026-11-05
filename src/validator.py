"""
Decentralized Validator Committee & Consensus Logic
Simulates on-chain validator reporting, Byzantine-resilient median aggregation,
and autonomous degradation detection for state rollback triggers.
"""

import numpy as np
from typing import Dict, List, Tuple
from src.models import NumPyOncologyClassifier

class ValidatorReport:
    def __init__(self, validator_id: int, accuracy: float, f1_score: float, loss: float):
        self.validator_id = validator_id
        self.accuracy = accuracy
        self.f1_score = f1_score
        self.loss = loss

class DecentralizedValidatorCommittee:
    """
    Simulates a rotating committee of validator hospitals.
    Evaluates candidate global models and reaches Byzantine-resilient consensus.
    """
    def __init__(
        self,
        validator_datasets: Dict[int, Tuple[np.ndarray, np.ndarray]],
        rollback_threshold: float = 0.07,  # Trigger rollback if accuracy drops > 7% below EMA
        ema_alpha: float = 0.3,            # Locked smoothing factor alpha = 0.3
        absolute_floor: float = 0.70       # Trigger rollback if median accuracy falls below 70%
    ):
        self.validator_datasets = validator_datasets
        self.rollback_threshold = rollback_threshold
        self.ema_alpha = ema_alpha
        self.absolute_floor = absolute_floor
        self.ema_acc = None
        self.metric_history: List[float] = []

    def evaluate_candidate(
        self,
        candidate_weights: Dict[str, np.ndarray],
        input_dim: int = 64,
        hidden_dim: int = 32
    ) -> Tuple[float, float, float]:
        """
        Each validator independently evaluates the candidate model on private test scans.
        Returns the Byzantine-resilient median (accuracy, f1_score, loss).
        """
        temp_model = NumPyOncologyClassifier(input_dim=input_dim, hidden_dim=hidden_dim)
        temp_model.weights = {k: v.copy() for k, v in candidate_weights.items()}

        acc_reports = []
        f1_reports = []
        loss_reports = []

        for v_id, (X_val, Y_val) in self.validator_datasets.items():
            metrics = temp_model.evaluate(X_val, Y_val)
            _, preds_prob = temp_model.forward(X_val)
            loss = temp_model.compute_loss(preds_prob, Y_val)

            acc_reports.append(metrics["accuracy"])
            f1_reports.append(metrics["f1_score"])
            loss_reports.append(loss)

        # Byzantine-resilient median aggregation (discarding extreme outliers)
        median_acc = float(np.median(acc_reports))
        median_f1 = float(np.median(f1_reports))
        median_loss = float(np.median(loss_reports))

        return median_acc, median_f1, median_loss

    def check_rollback_trigger(self, current_median_acc: float) -> Tuple[bool, str]:
        """
        Evaluates whether performance has degraded beyond the rollback threshold (Formula 2).
        Condition: (Acc_EMA - Acc_median > tau) OR (Acc_median < 0.70).
        Returns: (should_rollback, reason_description)
        """
        # If no EMA established yet, seed EMA with baseline
        if self.ema_acc is None:
            self.ema_acc = current_median_acc
            self.metric_history.append(current_median_acc)
            if current_median_acc < self.absolute_floor:
                reason = f"Absolute safety breach: Median Accuracy {current_median_acc:.3f} below floor {self.absolute_floor:.2f}"
                return True, reason
            return False, "Initial benchmark established"

        # Check degradation relative to EMA baseline
        degradation = self.ema_acc - current_median_acc

        if degradation > self.rollback_threshold or current_median_acc < self.absolute_floor:
            reason = (
                f"Degradation breach: Current Accuracy {current_median_acc:.3f} "
                f"dropped by {degradation:.3f} below EMA baseline {self.ema_acc:.3f} "
                f"(Threshold: {self.rollback_threshold})"
            )
            return True, reason

        # Nominal round: update EMA smoothed accuracy
        self.ema_acc = self.ema_alpha * current_median_acc + (1.0 - self.ema_alpha) * self.ema_acc
        self.metric_history.append(current_median_acc)
        return False, "Consensus verified: Performance nominal"
