"""Unit tests for drift-aware, validation-gated checkpoint recovery."""

from src.federation.drift_gate import ValidationGatedRecovery


def test_benign_drift_does_not_trigger_rollback():
    gate = ValidationGatedRecovery(f1_tolerance=0.05, loss_tolerance=0.15, hard_f1_floor=0.50)
    gate.evaluate_and_gate(round_id=0, candidate_state={"w": [1]}, macro_f1=0.85, balanced_accuracy=0.85, val_loss=0.40)
    _, d = gate.evaluate_and_gate(round_id=1, candidate_state={"w": [2]}, macro_f1=0.83, balanced_accuracy=0.84, val_loss=0.45)
    assert d.accepted is True
    assert d.rolled_back is False


def test_hard_floor_breach_rolls_back_immediately():
    gate = ValidationGatedRecovery(hard_f1_floor=0.50)
    _, init = gate.evaluate_and_gate(round_id=0, candidate_state={"w": [1]}, macro_f1=0.85, balanced_accuracy=0.85, val_loss=0.40)
    restored, d = gate.evaluate_and_gate(round_id=1, candidate_state={"w": [-9]}, macro_f1=0.25, balanced_accuracy=0.30, val_loss=2.20)
    assert d.accepted is False
    assert d.rolled_back is True
    assert d.reason == "hard_floor_breach"
    assert restored == {"w": [1]}
    assert d.verified_hash == init.verified_hash


def test_two_consecutive_soft_breaches_trigger_rollback():
    gate = ValidationGatedRecovery(f1_tolerance=0.04, consecutive_breach_limit=2, hard_f1_floor=0.50)
    gate.evaluate_and_gate(round_id=0, candidate_state={"w": [1]}, macro_f1=0.85, balanced_accuracy=0.85, val_loss=0.40)

    _, d1 = gate.evaluate_and_gate(round_id=1, candidate_state={"w": [2]}, macro_f1=0.78, balanced_accuracy=0.79, val_loss=0.50)
    assert d1.accepted is False
    assert d1.rolled_back is False
    assert d1.reason == "soft_breach_warning_1"

    restored, d2 = gate.evaluate_and_gate(round_id=2, candidate_state={"w": [3]}, macro_f1=0.77, balanced_accuracy=0.78, val_loss=0.52)
    assert d2.accepted is False
    assert d2.rolled_back is True
    assert d2.reason == "consecutive_tolerance_breach"
    assert restored == {"w": [1]}
