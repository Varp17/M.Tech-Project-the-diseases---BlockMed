"""
Unit and integration tests for DecentralizedValidatorCommittee
and autonomous state rollback triggers.
"""

import numpy as np
import pytest
from src.validator import DecentralizedValidatorCommittee
from src.models import NumPyOncologyClassifier
from src.checkpoint import CheckpointManager

def test_validator_committee_consensus():
    np.random.seed(42)
    # Create 3 synthetic validation datasets
    val_datasets = {}
    true_hyp = np.ones(64) / np.sqrt(64)
    for i in range(3):
        x = np.random.randn(40, 64) * 0.7 + 0.5 * true_hyp
        y = np.ones(40, dtype=int)
        val_datasets[i] = (x, y)

    committee = DecentralizedValidatorCommittee(val_datasets, rollback_threshold=0.07)
    clf = NumPyOncologyClassifier(seed=42)
    # Bias weights to predict class 1
    clf.weights["b2"] = np.array([[5.0]])

    med_acc, med_f1, med_loss = committee.evaluate_candidate(clf.weights)
    assert med_acc > 0.80

def test_rollback_trigger_on_degradation():
    val_datasets = {
        0: (np.random.randn(20, 64), np.ones(20, dtype=int))
    }
    committee = DecentralizedValidatorCommittee(val_datasets, rollback_threshold=0.07)

    # Establish high initial baseline
    rb, reason = committee.check_rollback_trigger(0.95)
    assert not rb
    assert committee.ema_acc == 0.95

    # Nominal round: 0.93 (drop of 0.02, within 0.07 threshold)
    rb_nom, _ = committee.check_rollback_trigger(0.93)
    assert not rb_nom

    # Severe degradation: drops to 0.75 (drop of > 0.07 from EMA)
    rb_deg, deg_reason = committee.check_rollback_trigger(0.75)
    assert rb_deg
    assert "Degradation breach" in deg_reason

def test_checkpoint_rollback_restoration(tmp_path):
    cm = CheckpointManager(checkpoint_dir=str(tmp_path))
    w_clean = {"W": np.array([1.0, 2.0, 3.0])}
    w_poisoned = {"W": np.array([-10.0, -20.0, -30.0])}

    cp_clean = cm.save_checkpoint(1, w_clean, {"acc": 0.95})
    cm.certify_checkpoint(cp_clean.state_hash)

    # Save candidate poisoned checkpoint (not certified)
    cp_bad = cm.save_checkpoint(2, w_poisoned, {"acc": 0.40})

    # Rollback to last certified checkpoint
    restored = cm.rollback_to_latest_verified()
    assert restored is not None
    assert restored.round_num == 1
    assert np.allclose(restored.state_dict["W"], w_clean["W"])
