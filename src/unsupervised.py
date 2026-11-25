"""
Unsupervised Learning & Anomaly Discovery Engine
Provides:
1. Vectorized K-Means Clustering for Unlabeled Disease Phenotypes (Latent Subtype Discovery)
2. Principal Component Analysis (PCA) for 64-dim -> 2D Manifold Projection
3. Unsupervised Byzantine Gradient Anomaly Scoring (Outlier Detection)
"""

import numpy as np
from typing import Dict, Any, List, Tuple, Optional

class UnsupervisedPhenotypeEngine:
    """
    Discovers latent disease sub-varieties and detects anomalous updates
    without requiring manual ground-truth labels.
    """
    def __init__(self, n_clusters: int = 4, max_iter: int = 20, seed: int = 42):
        self.n_clusters = n_clusters
        self.max_iter = max_iter
        self.seed = seed
        self.centroids: Optional[np.ndarray] = None
        self.cluster_labels: Optional[np.ndarray] = None
        self.pca_components: Optional[np.ndarray] = None
        self.pca_mean: Optional[np.ndarray] = None

    def fit_kmeans(self, X: np.ndarray) -> Dict[str, Any]:
        """
        Runs vectorized K-Means clustering to discover latent disease phenotypes.
        Returns cluster assignments, centroids, and inertia (within-cluster sum of squares).
        """
        rng = np.random.RandomState(self.seed)
        n_samples, n_features = X.shape
        k = min(self.n_clusters, n_samples)

        # Initialize centroids randomly from sample points
        random_indices = rng.choice(n_samples, k, replace=False)
        self.centroids = X[random_indices].copy()

        for iteration in range(self.max_iter):
            # Compute Euclidean distances from each point to all centroids: (N, K)
            # (x - c)^2 = x^2 - 2xc + c^2
            dists = np.linalg.norm(X[:, np.newaxis, :] - self.centroids[np.newaxis, :, :], axis=2)
            labels = np.argmin(dists, axis=1)

            new_centroids = np.zeros_like(self.centroids)
            for j in range(k):
                pts = X[labels == j]
                if len(pts) > 0:
                    new_centroids[j] = np.mean(pts, axis=0)
                else:
                    new_centroids[j] = self.centroids[j]

            # Check convergence
            if np.allclose(self.centroids, new_centroids, atol=1e-4):
                break
            self.centroids = new_centroids

        # Recompute exact labels and inertia at final converged centroids
        final_dists = np.linalg.norm(X[:, np.newaxis, :] - self.centroids[np.newaxis, :, :], axis=2)
        labels = np.argmin(final_dists, axis=1)
        self.cluster_labels = labels
        chosen_dists = np.min(final_dists, axis=1)
        inertia = float(np.sum(chosen_dists ** 2))

        # Cluster metadata
        cluster_counts = {j: int(np.sum(labels == j)) for j in range(k)}
        phenotype_names = {
            0: "Synthetic cluster A (uninterpreted)",
            1: "Synthetic cluster B (uninterpreted)",
            2: "Synthetic cluster C (uninterpreted)",
            3: "Synthetic cluster D (uninterpreted)"
        }

        return {
            "n_clusters": k,
            "clinical_use": False,
            "interpretation": "Cluster IDs are arbitrary; no clinical phenotype has been validated.",
            "inertia": round(inertia, 2),
            "cluster_distributions": cluster_counts,
            "phenotype_catalog": [
                {
                    "cluster_id": j,
                    "name": phenotype_names.get(j, f"Phenotype {j+1}"),
                    "patient_count": cluster_counts.get(j, 0),
                    "percentage": round(cluster_counts.get(j, 0) / max(1, n_samples) * 100, 1)
                }
                for j in range(k)
            ]
        }

    def compute_pca_2d(self, X: np.ndarray) -> np.ndarray:
        """
        Projects high-dimensional clinical vectors (64-dim) down to 2D coordinates for visual clustering.
        """
        self.pca_mean = np.mean(X, axis=0)
        X_centered = X - self.pca_mean

        # Covariance matrix and SVD / Eigendecomposition
        cov = np.cov(X_centered, rowvar=False)
        eigenvalues, eigenvectors = np.linalg.eigh(cov)

        # Sort eigenvalues in descending order
        idx = np.argsort(eigenvalues)[::-1]
        self.pca_components = eigenvectors[:, idx[:2]]

        # Project onto top 2 principal components
        coords_2d = np.dot(X_centered, self.pca_components)
        return coords_2d

    def detect_gradient_anomalies(self, client_updates: List[Dict[str, np.ndarray]]) -> List[Dict[str, Any]]:
        """
        Unsupervised anomaly detection over gradient updates across participating hospital nodes.
        Uses Median Absolute Deviation (MAD) to detect rogue/Byzantine updates without supervision.
        """
        if not client_updates:
            return []

        # Flatten updates into 1D vectors
        flat_vectors = []
        for upd in client_updates:
            flat = np.concatenate([v.flatten() for v in upd.values()])
            flat_vectors.append(flat)

        matrix = np.array(flat_vectors)  # (N_nodes, D)
        # Compute geometric median direction
        median_vec = np.median(matrix, axis=0)
        distances = np.linalg.norm(matrix - median_vec, axis=1)

        med_dist = np.median(distances)
        mad = np.median(np.abs(distances - med_dist)) + 1e-9
        threshold = med_dist + 2.5 * mad

        results = []
        for i, dist in enumerate(distances):
            is_anomaly = bool(dist > threshold)
            results.append({
                "hospital_index": i,
                "center_number": i + 1,
                "gradient_distance": round(float(dist), 4),
                "anomaly_score": round(float(dist / (med_dist + 1e-9)), 2),
                "is_unsupervised_anomaly": is_anomaly,
                "status": "FLAGGED_ANOMALOUS" if is_anomaly else "NORMAL"
            })
        return results
