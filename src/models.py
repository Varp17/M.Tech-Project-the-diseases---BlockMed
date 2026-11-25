"""Small NumPy MLP for the repository's synthetic binary research task.

No image architecture or clinically trained checkpoint is provided here.
"""

import numpy as np
from typing import Any, Dict, Tuple
from src.evaluation import binary_classification_metrics

class NumPyOncologyClassifier:
    """
    Vectorized binary classifier compatible with federated parameter updates.
    It has not been trained or validated on BreakHis or other patient images.
    """
    def __init__(self, input_dim: int = 64, hidden_dim: int = 32, lr: float = 0.05, seed: int = 42):
        if input_dim < 1 or hidden_dim < 1 or not np.isfinite(lr) or lr <= 0:
            raise ValueError("Model dimensions and learning rate must be positive")
        self.rng = np.random.RandomState(seed)
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.lr = lr

        # He initialization
        self.weights = {
            "W1": self.rng.randn(input_dim, hidden_dim) * np.sqrt(2.0 / input_dim),
            "b1": np.zeros((1, hidden_dim)),
            "W2": self.rng.randn(hidden_dim, 1) * np.sqrt(2.0 / hidden_dim),
            "b2": np.zeros((1, 1))
        }
        # Momentum velocity buffers & regularizer
        self.velocities = {
            "W1": np.zeros_like(self.weights["W1"]),
            "b1": np.zeros_like(self.weights["b1"]),
            "W2": np.zeros_like(self.weights["W2"]),
            "b2": np.zeros_like(self.weights["b2"])
        }
        self.momentum = 0.85
        self.weight_decay = 1e-4

    def _sigmoid(self, z: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(z, -15.0, 15.0)))

    def forward(self, X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        X = np.asarray(X, dtype=float)
        if X.ndim != 2 or X.shape[1] != self.input_dim or not len(X) or not np.all(np.isfinite(X)):
            raise ValueError(f"Expected a nonempty finite matrix with {self.input_dim} features")
        # Layer 1 (ReLU)
        Z1 = np.dot(X, self.weights["W1"]) + self.weights["b1"]
        A1 = np.maximum(0, Z1)

        # Layer 2 (Sigmoid)
        Z2 = np.dot(A1, self.weights["W2"]) + self.weights["b2"]
        A2 = self._sigmoid(Z2)
        return A1, A2

    def compute_loss(self, y_pred: np.ndarray, y_true: np.ndarray) -> float:
        y_t = y_true.reshape(-1, 1)
        y_clipped = np.clip(y_pred, 1e-12, 1.0 - 1e-12)
        loss = -np.mean(y_t * np.log(y_clipped) + (1.0 - y_t) * np.log(1.0 - y_clipped))
        return float(loss)

    def train_epoch(
        self,
        X: np.ndarray,
        Y: np.ndarray,
        epochs: int = 5,
        batch_size: int = 32,
        return_metrics: bool = False
    ):
        """
        Runs local mini-batch SGD training with momentum and gradient norm tracking.
        Returns:
            - If return_metrics is False: delta_update (Dict[str, np.ndarray])
            - If return_metrics is True: Tuple[Dict[str, np.ndarray], Dict[str, Any]]
        """
        X = np.asarray(X, dtype=float)
        Y = np.asarray(Y).reshape(-1)
        if epochs < 1 or batch_size < 1 or not isinstance(epochs, int) or not isinstance(batch_size, int):
            raise ValueError("epochs and batch_size must be positive integers")
        if X.ndim != 2 or len(X) != len(Y) or not len(Y) or not np.all(np.isin(Y, [0, 1])):
            raise ValueError("Training requires matching nonempty features and binary labels")
        initial_weights = {k: v.copy() for k, v in self.weights.items()}
        num_samples = X.shape[0]

        # Initial baseline loss before backprop
        _, init_pred = self.forward(X)
        loss_initial = self.compute_loss(init_pred, Y)

        total_grad_norm_sq = 0.0
        total_steps = 0

        for _ in range(epochs):
            indices = self.rng.permutation(num_samples)
            X_shuffled = X[indices]
            Y_shuffled = Y[indices]

            for start_idx in range(0, num_samples, batch_size):
                end_idx = min(start_idx + batch_size, num_samples)
                xb = X_shuffled[start_idx:end_idx]
                yb = Y_shuffled[start_idx:end_idx].reshape(-1, 1)
                m = xb.shape[0]

                # 1. Forward pass
                A1, A2 = self.forward(xb)

                # 2. Backpropagation gradients
                dZ2 = A2 - yb
                dW2 = (np.dot(A1.T, dZ2) / m) + self.weight_decay * self.weights["W2"]
                db2 = np.sum(dZ2, axis=0, keepdims=True) / m

                dA1 = np.dot(dZ2, self.weights["W2"].T)
                dZ1 = dA1 * (A1 > 0)
                dW1 = (np.dot(xb.T, dZ1) / m) + self.weight_decay * self.weights["W1"]
                db1 = np.sum(dZ1, axis=0, keepdims=True) / m

                # Track gradient magnitudes
                step_norm_sq = float(np.sum(dW1**2) + np.sum(dW2**2))
                total_grad_norm_sq += step_norm_sq
                total_steps += 1

                # 3. Momentum gradient descent update
                self.velocities["W1"] = self.momentum * self.velocities["W1"] + (1 - self.momentum) * dW1
                self.velocities["b1"] = self.momentum * self.velocities["b1"] + (1 - self.momentum) * db1
                self.velocities["W2"] = self.momentum * self.velocities["W2"] + (1 - self.momentum) * dW2
                self.velocities["b2"] = self.momentum * self.velocities["b2"] + (1 - self.momentum) * db2

                self.weights["W1"] -= self.lr * self.velocities["W1"]
                self.weights["b1"] -= self.lr * self.velocities["b1"]
                self.weights["W2"] -= self.lr * self.velocities["W2"]
                self.weights["b2"] -= self.lr * self.velocities["b2"]

        # Post-training loss after backpropagation
        _, final_pred = self.forward(X)
        loss_final = self.compute_loss(final_pred, Y)
        loss_reduction = float(max(0.0, (loss_initial - loss_final) / (loss_initial + 1e-9) * 100.0))
        avg_grad_norm = float(np.sqrt(total_grad_norm_sq / max(1, total_steps)))

        # Delta parameter update = (W_trained - W_initial)
        delta_update = {k: self.weights[k] - initial_weights[k] for k in self.weights}

        metrics = {
            "loss_initial": round(loss_initial, 4),
            "loss_final": round(loss_final, 4),
            "loss_reduction_percent": round(loss_reduction, 2),
            "gradient_l2_norm": round(avg_grad_norm, 5),
            "backprop_steps": total_steps
        }

        if return_metrics:
            return delta_update, metrics
        return delta_update

    def evaluate(self, X: np.ndarray, Y: np.ndarray) -> Dict[str, Any]:
        """Evaluate binary synthetic labels; scores are not clinical probabilities."""
        _, preds_prob = self.forward(X)
        return binary_classification_metrics(Y, preds_prob)

    def apply_update(self, aggregated_update: Dict[str, np.ndarray]):
        """Updates global weights by adding aggregated gradient updates."""
        self._validate_weights(aggregated_update)
        for k in self.weights:
            self.weights[k] += aggregated_update[k]

    def _validate_weights(self, weights: Dict[str, np.ndarray]):
        if weights.keys() != self.weights.keys() or any(
            np.shape(weights[k]) != self.weights[k].shape or not np.all(np.isfinite(weights[k]))
            for k in self.weights
        ):
            raise ValueError("Model weights must match the finite parameter schema")

    def set_weights(self, weights: Dict[str, np.ndarray], reset_optimizer: bool = True):
        """Synchronize to a global snapshot without stale local momentum."""
        self._validate_weights(weights)
        self.weights = {k: np.array(v, dtype=float, copy=True) for k, v in weights.items()}
        if reset_optimizer:
            self.velocities = {k: np.zeros_like(v) for k, v in self.weights.items()}
