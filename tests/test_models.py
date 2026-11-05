"""
Unit and integration tests for NumPyOncologyClassifier,
loss calculation, momentum SGD, and evaluation metrics.
"""

import numpy as np
import pytest
from src.models import NumPyOncologyClassifier

def test_classifier_initialization():
    clf = NumPyOncologyClassifier(input_dim=64, hidden_dim=32, lr=0.05, seed=42)
    assert clf.weights["W1"].shape == (64, 32)
    assert clf.weights["b1"].shape == (1, 32)
    assert clf.weights["W2"].shape == (32, 1)
    assert clf.weights["b2"].shape == (1, 1)
    assert clf.momentum == 0.85

def test_classifier_forward():
    clf = NumPyOncologyClassifier(seed=42)
    X = np.random.randn(10, 64)
    A1, A2 = clf.forward(X)
    assert A1.shape == (10, 32)
    assert A2.shape == (10, 1)
    # Sigmoid outputs must be strictly in [0, 1]
    assert np.all(A2 >= 0.0) and np.all(A2 <= 1.0)

def test_train_epoch_reduces_loss():
    np.random.seed(42)
    clf = NumPyOncologyClassifier(seed=42)
    X = np.random.randn(100, 64)
    Y = (X[:, 0] > 0).astype(int)

    delta, metrics = clf.train_epoch(X, Y, epochs=3, batch_size=32, return_metrics=True)
    assert "loss_initial" in metrics
    assert "loss_final" in metrics
    assert "loss_reduction_percent" in metrics
    assert "gradient_l2_norm" in metrics
    assert metrics["loss_final"] <= metrics["loss_initial"]
    assert metrics["gradient_l2_norm"] > 0.0
    assert "W1" in delta and "W2" in delta

def test_classifier_evaluation():
    clf = NumPyOncologyClassifier(seed=42)
    X = np.random.randn(50, 64)
    Y = np.random.randint(0, 2, size=50)

    eval_m = clf.evaluate(X, Y)
    assert 0.0 <= eval_m["accuracy"] <= 1.0
    assert 0.0 <= eval_m["precision"] <= 1.0
    assert 0.0 <= eval_m["recall"] <= 1.0
    assert 0.0 <= eval_m["f1_score"] <= 1.0
