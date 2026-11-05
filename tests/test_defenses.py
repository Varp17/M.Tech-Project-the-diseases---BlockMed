"""
Unit and integration tests for Byzantine defenses:
FLTrust trust bootstrapping, coordinate-wise median, trimmed mean,
and game-theoretic dynamic stake slashing.
"""

import numpy as np
import pytest
from src.defenses import (
    FLTrustAggregator,
    CoordinateWiseMedianAggregator,
    TrimmedMeanAggregator,
    DynamicSlashingCalculator,
    flatten_weights,
    unflatten_weights
)

def test_flatten_unflatten_identity():
    ref = {
        "W1": np.random.randn(64, 32),
        "b1": np.zeros((1, 32)),
        "W2": np.random.randn(32, 1),
        "b2": np.zeros((1, 1))
    }
    flat = flatten_weights(ref)
    assert flat.ndim == 1
    assert len(flat) == (64 * 32 + 32 + 32 * 1 + 1)

    reconstructed = unflatten_weights(flat, ref)
    for k in ref:
        assert np.allclose(ref[k], reconstructed[k])

def test_fltrust_aligned_clients():
    fltrust = FLTrustAggregator()
    g0 = {
        "W1": np.ones((4, 2)),
        "b1": np.ones((1, 2))
    }
    # Aligned client
    c_aligned = {k: v.copy() for k, v in g0.items()}
    # Opposed / Sign-flipped client
    c_opposed = {k: -v.copy() for k, v in g0.items()}

    agg, ts = fltrust.aggregate([c_aligned, c_opposed], g0)
    assert ts[0] > 0.99  # Aligned client gets high trust
    assert ts[1] == 0.0  # Inverted client gets zero trust (ReLU)

def test_coordinate_wise_median():
    median_agg = CoordinateWiseMedianAggregator()
    u1 = {"W": np.array([1.0, 2.0, 3.0])}
    u2 = {"W": np.array([100.0, 2.0, 3.0])}  # Outlier in coord 0
    u3 = {"W": np.array([1.1, 2.1, 3.1])}

    res = median_agg.aggregate([u1, u2, u3])
    # Median of [1.0, 100.0, 1.1] is 1.1
    assert np.isclose(res["W"][0], 1.1)

def test_trimmed_mean():
    tm_agg = TrimmedMeanAggregator(beta=0.2)
    updates = [{"W": np.array([float(i)])} for i in range(10)]
    res = tm_agg.aggregate(updates)
    assert 4.0 <= res["W"][0] <= 5.0

def test_dynamic_slashing():
    slasher = DynamicSlashingCalculator(base_stake=40.0)
    # Severe divergence
    penalty, quar = slasher.compute_slashing(trust_score=0.0, cosine_divergence=0.8)
    assert penalty > 0.0
    assert quar is True

    # Complete sign-flipping adversary triggers full 40.0 ETH forfeiture
    penalty_max, quar_max = slasher.compute_slashing(trust_score=0.0, cosine_divergence=1.0)
    assert np.isclose(penalty_max, 40.0)
    assert quar_max is True

    # Clean node
    p_clean, q_clean = slasher.compute_slashing(trust_score=0.9, cosine_divergence=0.05)
    assert p_clean == 0.0
    assert q_clean is False

def test_byzantine_adversary_stress_30_to_40_percent():
    fltrust = FLTrustAggregator()
    g0 = {"W1": np.ones((64, 32)), "b1": np.ones((1, 32))}

    # Simulate 10 nodes with 40% Byzantine (4 malicious nodes)
    client_updates = []
    for i in range(6):  # 6 honest nodes (60%)
        noise = np.random.normal(0, 0.05, size=(64, 32))
        client_updates.append({"W1": g0["W1"] + noise, "b1": g0["b1"]})

    for i in range(4):  # 4 Byzantine nodes (40% malicious)
        if i % 2 == 0:
            # Sign-flipping
            client_updates.append({"W1": -g0["W1"] * 5.0, "b1": -g0["b1"]})
        else:
            # Extreme noise injection
            client_updates.append({"W1": np.random.randn(64, 32) * 50.0, "b1": np.zeros((1, 32))})

    agg, trust_scores = fltrust.aggregate(client_updates, g0)
    # Assert all honest nodes receive positive trust
    for h in range(6):
        assert trust_scores[h] > 0.85
    # Assert all 4 Byzantine nodes are neutralized (assigned 0 trust or heavily suppressed)
    for b in range(6, 10):
        assert trust_scores[b] < 0.15

def test_checkpoint_sha256_determinism():
    from src.checkpoint import CheckpointManager
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        cm = CheckpointManager(checkpoint_dir=tmpdir)
        weights = {"W1": np.array([[1.0, 2.0], [3.0, 4.0]]), "b1": np.array([[0.5, 0.5]])}
        
        # Hash twice with identical weights
        h1 = cm._compute_state_hash(weights)
        h2 = cm._compute_state_hash(weights)
        assert h1 == h2
        assert len(h1) == 64  # Valid SHA-256 hex string

