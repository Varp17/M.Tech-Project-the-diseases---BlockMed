"""
Unit tests for UnsupervisedPhenotypeEngine:
Vectorized K-Means clustering, PCA 2D projection, and MAD gradient anomaly scoring.
"""

import numpy as np
import pytest
from src.unsupervised import UnsupervisedPhenotypeEngine

def test_kmeans_clustering():
    engine = UnsupervisedPhenotypeEngine(n_clusters=4, max_iter=15, seed=42)
    # Generate 4 distinct spatial clusters
    c1 = np.random.randn(25, 64) + np.array([5.0] * 64)
    c2 = np.random.randn(25, 64) - np.array([5.0] * 64)
    c3 = np.random.randn(25, 64) + np.array([10.0] * 64)
    c4 = np.random.randn(25, 64) - np.array([10.0] * 64)
    X = np.vstack([c1, c2, c3, c4])

    summary = engine.fit_kmeans(X)
    assert summary["n_clusters"] == 4
    assert summary["inertia"] > 0.0
    assert len(summary["phenotype_catalog"]) == 4
    assert sum(c["patient_count"] for c in summary["phenotype_catalog"]) == 100

def test_pca_2d_projection():
    engine = UnsupervisedPhenotypeEngine(seed=42)
    X = np.random.randn(50, 64)
    coords = engine.compute_pca_2d(X)
    assert coords.shape == (50, 2)
    # Variance along PC1 should be >= PC2
    var1 = np.var(coords[:, 0])
    var2 = np.var(coords[:, 1])
    assert var1 >= var2

def test_mad_gradient_anomaly_detection():
    engine = UnsupervisedPhenotypeEngine()
    # 7 normal updates
    clean_updates = [{"W": np.random.normal(0.0, 0.05, size=(10, 10))} for _ in range(7)]
    # 2 anomalous updates with large divergent norms
    anom1 = {"W": np.random.normal(5.0, 1.0, size=(10, 10))}
    anom2 = {"W": np.random.normal(-5.0, 1.0, size=(10, 10))}
    all_updates = clean_updates + [anom1, anom2]

    results = engine.detect_gradient_anomalies(all_updates)
    assert len(results) == 9
    # Anomalous updates should be flagged
    assert results[7]["is_unsupervised_anomaly"] is True
    assert results[8]["is_unsupervised_anomaly"] is True
