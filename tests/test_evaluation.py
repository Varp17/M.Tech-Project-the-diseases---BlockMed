"""Regression checks for evaluation correctness, split independence and reproducibility."""
import json
import numpy as np
import pytest
from src.dataset import OncologyHospitalDataset
from src.evaluation import binary_classification_metrics
from src.models import NumPyOncologyClassifier
from src.fl_simulation import run_federated_simulation
from src.inference import ClinicalCopilotEngine
from src.unsupervised import UnsupervisedPhenotypeEngine


def test_metrics_known_confusion_ranking_and_calibration():
    metrics = binary_classification_metrics([0, 0, 1, 1], [.1, .4, .35, .8])
    assert metrics["confusion_matrix"] == {"true_negative": 2, "false_positive": 0, "false_negative": 1, "true_positive": 1}
    assert metrics["accuracy"] == .75
    assert metrics["precision"] == 1
    assert metrics["recall"] == .5
    assert metrics["specificity"] == 1
    assert metrics["f1_score"] == pytest.approx(2/3)
    assert metrics["auroc"] == .75
    assert metrics["average_precision"] == pytest.approx(5/6)
    assert metrics["brier_score"] == pytest.approx(.158125)
    assert sum(row["count"] for row in metrics["calibration_bins"]) == 4
    low, high = metrics["confidence_intervals"]["recall"]
    assert 0 <= low < .5 < high <= 1
    assert json.dumps(metrics, allow_nan=False)


def test_ties_and_single_class_metrics_are_explicit():
    metrics = binary_classification_metrics([0, 1], [.5, .5])
    assert metrics["auroc"] == .5
    assert metrics["average_precision"] == .5
    metrics = binary_classification_metrics([0, 0], [.1, .2])
    assert metrics["auroc"] is None
    assert metrics["average_precision"] is None
    assert metrics["confidence_intervals"]["recall"] is None
    assert "recall" in metrics["undefined_metrics"]
    assert "f1_score" in metrics["undefined_metrics"]
    # A nonzero false-positive or false-negative count defines F1 as zero;
    # only the empty denominator is an undefined zero-convention result.
    assert "f1_score" not in binary_classification_metrics([0, 0], [.7, .1])["undefined_metrics"]
    assert "f1_score" not in binary_classification_metrics([1, 1], [.1, .2])["undefined_metrics"]
    for labels, scores in [([], []), ([0, 1], [1]), ([2], [.5]), ([0], [float("nan")]), ([0], [1.1])]:
        with pytest.raises(ValueError):
            binary_classification_metrics(labels, scores)


def test_dataset_splits_are_disjoint_reproducible_and_cover_odd_sizes():
    dataset = OncologyHospitalDataset(num_hospitals=3, validation_samples_per_hospital=81, evaluation_samples=401)
    parts = [dataset.get_hospital_data(i) for i in range(3)]
    parts += [dataset.get_hospital_validation_data(i) for i in range(3)]
    parts += [dataset.get_server_root_data(), dataset.get_server_evaluation_data()]
    seen = set()
    for X, Y in parts:
        rows = {row.tobytes() for row in X}
        assert not rows.intersection(seen)
        seen.update(rows)
        assert len(X) == len(Y)
        assert set(Y) <= {0, 1}
    assert len(dataset.get_server_evaluation_data()[1]) == 401
    copy = OncologyHospitalDataset(num_hospitals=3, validation_samples_per_hospital=81, evaluation_samples=401)
    np.testing.assert_array_equal(dataset.get_server_evaluation_data()[0], copy.get_server_evaluation_data()[0])
    with pytest.raises(KeyError):
        dataset.get_hospital_validation_data(99)


def test_ml_operations_do_not_change_global_random_state():
    np.random.seed(901)
    expected = np.random.random(5)
    np.random.seed(901)
    model = NumPyOncologyClassifier()
    dataset = OncologyHospitalDataset(num_hospitals=2)
    engine = ClinicalCopilotEngine(model)
    engine.predict_biopsy_features(np.ones(64))
    dataset.generate_disease_vector("breast_cancer", seed=3)
    model.train_epoch(*dataset.get_hospital_data(0), epochs=1)
    UnsupervisedPhenotypeEngine().fit_kmeans(dataset.get_hospital_data(0)[0])
    np.testing.assert_array_equal(np.random.random(5), expected)


def test_global_sync_resets_old_momentum_and_copies_weights():
    dataset = OncologyHospitalDataset(num_hospitals=1)
    model = NumPyOncologyClassifier()
    snapshot = {key: value.copy() for key, value in model.weights.items()}
    model.train_epoch(*dataset.get_hospital_data(0), epochs=1)
    assert any(np.any(v) for v in model.velocities.values())
    model.set_weights(snapshot)
    assert all(not np.any(v) for v in model.velocities.values())
    model.weights["b2"] += 1
    assert snapshot["b2"][0, 0] == 0
    with pytest.raises(ValueError):
        model.set_weights({"bad": np.zeros(1)})


def test_seeded_noise_experiment_is_reproducible_without_oracle_slashing():
    arguments = dict(num_rounds=2, num_hospitals=4, byzantine_ratio=.25,
                     attack_type="noise", attack_start_round=1, seed=17)
    first = run_federated_simulation(**arguments)
    second = run_federated_simulation(**arguments)
    assert first == second
    assert first["cumulative_slashed_stake"] == [0, 0]
    assert first["split_provenance"]["monitor_used_for_training"] is False
    assert all(row["sample_count"] == 400 for row in first["evaluation_metrics"])
    assert len(first["loss"]) == 2
