"""
Adversarial Poisoning Attack Suite
Implements:
1. Label Flipping Attack (Untargeted / Targeted Data Poisoning)
2. Sign Flipping Attack (Byzantine Model Poisoning)
3. Additive Gaussian Noise Attack
4. Model Replacement Scaling Attack (Sun et al.)
5. Neurotoxin Stealth Backdoor (Zhang et al.)
"""

import numpy as np
from typing import Dict, List, Optional

class LabelFlippingAttack:
    """
    Flips diagnostic ground truth labels during local client training.
    In Oncology: 0 (Benign) <-> 1 (Malignant).
    """
    def __init__(self, source_class: int = 0, target_class: int = 1):
        self.source_class = source_class
        self.target_class = target_class

    def poison_batch(self, labels: np.ndarray) -> np.ndarray:
        poisoned = labels.copy()
        mask = (labels == self.source_class)
        poisoned[mask] = self.target_class
        return poisoned

class SignFlippingAttack:
    """
    Reverses gradient descent direction: g_malicious = -alpha * g_clean.
    Forces the global model toward divergence or poor local minima.
    """
    def __init__(self, scaling_factor: float = 1.0):
        self.scaling_factor = scaling_factor

    def craft_poisoned_update(self, clean_update: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
        return {k: -self.scaling_factor * v for k, v in clean_update.items()}

class AdditiveGaussianNoiseAttack:
    """
    Injects high-variance zero-mean Gaussian noise to destroy parameter convergence.
    """
    def __init__(self, std_dev: float = 0.5, rng=None):
        self.std_dev = std_dev
        self.rng = rng if rng is not None else np.random.RandomState(42)

    def craft_poisoned_update(self, clean_update: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
        poisoned = {}
        for k, v in clean_update.items():
            noise = self.rng.normal(loc=0.0, scale=self.std_dev, size=v.shape)
            poisoned[k] = v + noise
        return poisoned

class ModelReplacementAttack:
    """
    Scales the malicious update by factor gamma = N / eta to replace the entire global model
    in a single round of federated averaging.
    """
    def __init__(self, total_clients: int, learning_rate: float = 0.01):
        self.gamma = total_clients / max(learning_rate, 1e-4)

    def craft_poisoned_update(self, stealth_backdoor_update: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
        return {k: self.gamma * v for k, v in stealth_backdoor_update.items()}

class NeurotoxinStealthBackdoor:
    """
    Simplified sparse-update perturbation inspired by Neurotoxin.
    This does not train a trigger or establish backdoor attack success rate.
    """
    def __init__(self, sparsity_percentile: float = 30.0, poison_scale: float = 1.2, rng=None):
        self.sparsity_percentile = sparsity_percentile
        self.poison_scale = poison_scale
        self.rng = rng if rng is not None else np.random.RandomState(42)

    def craft_poisoned_update(
        self,
        clean_update: Dict[str, np.ndarray],
        historical_gradient_frequencies: Optional[Dict[str, np.ndarray]] = None
    ) -> Dict[str, np.ndarray]:
        poisoned = {}
        for k, v in clean_update.items():
            if historical_gradient_frequencies and k in historical_gradient_frequencies:
                freq = historical_gradient_frequencies[k]
                threshold = np.percentile(freq, self.sparsity_percentile)
                # Only inject poison into inactive coordinates (low gradient activity)
                mask = (freq <= threshold)
                poison_vec = v.copy()
                poison_vec[mask] = v[mask] * self.poison_scale + self.rng.normal(0, 0.01, size=v[mask].shape)
                poisoned[k] = poison_vec
            else:
                # Default heuristic: update smallest 20% magnitude weights
                flat_abs = np.abs(v)
                threshold = np.percentile(flat_abs, self.sparsity_percentile)
                mask = (flat_abs <= threshold)
                poison_vec = v.copy()
                poison_vec[mask] = -v[mask] * self.poison_scale
                poisoned[k] = poison_vec
        return poisoned

class StealthEvasionPoisoningAttack:
    """
    Synthetic reference-aware perturbation heuristic.
    Positive trust or validation degradation is not guaranteed; this is not a
    faithful reproduction of a published attack or an orthogonal projection.
    """
    def __init__(self, alignment_factor: float = 0.6, poison_intensity: float = 1.8, rng=None):
        self.alignment_factor = alignment_factor
        self.poison_intensity = poison_intensity
        self.rng = rng if rng is not None else np.random.RandomState(42)

    def craft_poisoned_update(
        self,
        clean_update: Dict[str, np.ndarray],
        server_reference_update: Optional[Dict[str, np.ndarray]] = None
    ) -> Dict[str, np.ndarray]:
        poisoned = {}
        for k, v in clean_update.items():
            ref = server_reference_update[k] if (server_reference_update and k in server_reference_update) else v
            # Maintain positive projection along reference vector, but inject disruptive noise
            noise = self.rng.randn(*v.shape) * 0.05
            poisoned[k] = (self.alignment_factor * ref) - (self.poison_intensity * np.sign(ref) * np.abs(v)) + noise
        return poisoned

