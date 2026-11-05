"""
Byzantine-Robust Defense Algorithms
Implements:
1. FLTrust: Magnitude-normalized cosine trust bootstrapping (Cao et al., NDSS 2021)
2. Coordinate-wise Median (Yin et al., ICML 2018)
3. Coordinate-wise Trimmed Mean
4. Multi-Krum (Blanchard et al., NeurIPS 2017)
5. Dynamic Slashing and Quarantine Penalty Calculator
"""

import numpy as np
from typing import List, Dict, Tuple, Any

def flatten_weights(weights: Dict[str, np.ndarray]) -> np.ndarray:
    """Flattens a dictionary of weight arrays into a single 1D numpy vector."""
    return np.concatenate([w.flatten() for key, w in sorted(weights.items())])

def unflatten_weights(flat_vec: np.ndarray, reference_weights: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    """Reconstructs weight dictionary from a 1D vector using a reference shape template."""
    reconstructed = {}
    idx = 0
    for key, val in sorted(reference_weights.items()):
        size = val.size
        reconstructed[key] = flat_vec[idx:idx + size].reshape(val.shape)
        idx += size
    return reconstructed

class FLTrustAggregator:
    """
    Byzantine-Robust FLTrust Aggregator via Trust Bootstrapping.
    Computes magnitude-normalized cosine similarity against a clean reference update g_0.
    """
    def __init__(self, eps: float = 1e-9):
        self.eps = eps

    def aggregate(
        self,
        client_updates: List[Dict[str, np.ndarray]],
        server_reference_update: Dict[str, np.ndarray]
    ) -> Tuple[Dict[str, np.ndarray], List[float]]:
        """
        Aggregates client model updates using magnitude-normalized trust bootstrapping.
        Returns:
            aggregated_update: Dict of parameter updates
            trust_scores: List of float trust scores for each client
        """
        g0_flat = flatten_weights(server_reference_update)
        g0_norm = np.linalg.norm(g0_flat) + self.eps

        client_flats = [flatten_weights(u) for u in client_updates]
        trust_scores = []
        normalized_updates = []

        for g_k in client_flats:
            gk_norm = np.linalg.norm(g_k) + self.eps
            # Cosine similarity
            cos_sim = np.dot(g_k, g0_flat) / (gk_norm * g0_norm)
            # Trust score TS_k = ReLU(cos_sim)
            ts_k = max(0.0, float(cos_sim))
            trust_scores.append(ts_k)

            # Magnitude normalization: (||g0|| / ||gk||) * gk
            g_k_normalized = (g0_norm / gk_norm) * g_k
            normalized_updates.append(g_k_normalized)

        sum_ts = sum(trust_scores)
        if sum_ts <= self.eps:
            # Fallback: if all clients received zero trust, rely strictly on server reference update
            return server_reference_update, trust_scores

        # Weighted aggregation
        aggregated_flat = np.zeros_like(g0_flat)
        for ts_k, g_norm in zip(trust_scores, normalized_updates):
            aggregated_flat += (ts_k / sum_ts) * g_norm

        aggregated_dict = unflatten_weights(aggregated_flat, server_reference_update)
        return aggregated_dict, trust_scores

class CoordinateWiseMedianAggregator:
    """Computes coordinate-wise median across client updates."""
    def aggregate(self, client_updates: List[Dict[str, np.ndarray]]) -> Dict[str, np.ndarray]:
        client_flats = np.array([flatten_weights(u) for u in client_updates])
        median_flat = np.median(client_flats, axis=0)
        return unflatten_weights(median_flat, client_updates[0])

class TrimmedMeanAggregator:
    """Computes coordinate-wise trimmed mean discarding extreme β values from top and bottom."""
    def __init__(self, beta: float = 0.1):
        self.beta = beta

    def aggregate(self, client_updates: List[Dict[str, np.ndarray]]) -> Dict[str, np.ndarray]:
        client_flats = np.array([flatten_weights(u) for u in client_updates])
        n = client_flats.shape[0]
        trim_count = int(self.beta * n)
        
        # Sort across client dimension
        sorted_flats = np.sort(client_flats, axis=0)
        if 2 * trim_count >= n:
            trimmed = sorted_flats
        else:
            trimmed = sorted_flats[trim_count: n - trim_count]
            
        mean_flat = np.mean(trimmed, axis=0)
        return unflatten_weights(mean_flat, client_updates[0])

class DynamicSlashingCalculator:
    """
    Computes economic staking penalties and quarantine status for Byzantine nodes.
    """
    def __init__(self, base_stake: float = 100.0, penalty_factor: float = 2.0):
        self.base_stake = base_stake
        self.penalty_factor = penalty_factor

    def compute_slashing(self, trust_score: float, cosine_divergence: float) -> Tuple[float, bool]:
        """
        Returns (slashed_amount, quarantine_flag).
        """
        if trust_score == 0.0 and cosine_divergence > 0.5:
            # Severe poisoning detected
            penalty = min(self.base_stake, self.base_stake * cosine_divergence * self.penalty_factor)
            return penalty, True
        elif trust_score < 0.1:
            # Minor divergence / suspicion
            penalty = self.base_stake * 0.1
            return penalty, False
        return 0.0, False
