"""Synthetic Gaussian task with Dirichlet label imbalance and domain offsets.

No patient images, real scanner measurements or clinical annotations are loaded.
Named diseases/benchmarks are research context only, not trained capabilities.
"""

import numpy as np
from typing import Dict, List, Tuple, Any, Optional

class OncologyHospitalDataset:
    """
    Artificial task with three illustrative feature-space offsets.
    These offsets have not been measured or validated against physical scanners.
    """
    def __init__(
        self,
        num_hospitals: int = 10,
        samples_per_hospital: int = 200,
        feature_dim: int = 64,
        dirichlet_alpha: float = 0.5,
        seed: int = 42,
        validation_samples_per_hospital: int = 80,
        evaluation_samples: int = 400
    ):
        if min(num_hospitals, samples_per_hospital, feature_dim, validation_samples_per_hospital, evaluation_samples) < 1:
            raise ValueError("Dataset dimensions and split sizes must be positive")
        if dirichlet_alpha <= 0:
            raise ValueError("dirichlet_alpha must be positive")
        self.num_hospitals = num_hospitals
        self.samples_per_hospital = samples_per_hospital
        self.feature_dim = feature_dim
        self.dirichlet_alpha = dirichlet_alpha
        self.rng = np.random.RandomState(seed)
        self.seed = seed

        # Artificial binary decision direction
        self.true_hyperplane = self.rng.randn(feature_dim)
        self.true_hyperplane /= np.linalg.norm(self.true_hyperplane)

        # Illustrative domain shifts in an artificial feature space
        self.scanner_shifts = [
            self.rng.normal(0.08, 0.02, size=feature_dim),  # Illustrative scanner shift only
            np.zeros(feature_dim),                           # Scanner 1 (Center B - Aperio / Baseline reference)
            self.rng.normal(-0.08, 0.02, size=feature_dim)
        ]

        self.hospital_data = self._generate_heterogeneous_partitions()
        self.root_dataset = self._generate_server_root_dataset(samples=80)
        # Independent draws; neither validation nor evaluation examples are
        # returned to local or reference training. These are synthetic splits,
        # not patient cohorts or evidence of external clinical validity.
        self.validation_data = {
            i: self._generate_balanced_split(validation_samples_per_hospital, self.scanner_shifts[i % 3])
            for i in range(num_hospitals)
        }
        self.evaluation_dataset = self._generate_balanced_split(evaluation_samples, np.zeros(feature_dim))
        self.disease_catalog = self._initialize_disease_catalog()

    def _initialize_disease_catalog(self) -> Dict[str, Dict[str, Any]]:
        """Research topic catalog; the corresponding image models are absent."""
        return {
            "breast_cancer": {
                "name": "Invasive Breast Carcinoma (IDC vs. Fibroadenoma)",
                "modality": "Histopathology (Microscopic Biopsy H&E)",
                "icd_11": "2C61 (Invasive carcinoma of breast)",
                "benchmark": "BreakHis (primary breast histopathology); CAMELYON17 is a separate lymph-node metastasis task",
                "scanner_specs": "Hamamatsu NanoZoomer & Aperio AT2 (40x-400x)",
                "key_biomarkers": "Nuclear pleomorphism, hyperchromatic crowding, mitotic index, tubule architecture"
            },
            "tuberculosis": {
                "name": "Pulmonary Tuberculosis (Apical Cavitary TB)",
                "modality": "Digital Chest Radiography (CXR PA View)",
                "icd_11": "1B10 (Respiratory tuberculosis)",
                "benchmark": "Shenzhen / Montgomery TB datasets (not integrated)",
                "scanner_specs": "Flat-panel digital detector PA projection",
                "key_biomarkers": "Apical cavitary infiltrates, nodular consolidation, pleural blunting"
            },
            "pneumonia": {
                "name": "Pneumonia (dataset-defined target vs. normal)",
                "modality": "Digital Chest Radiography (CXR PA View)",
                "icd_11": "CA40 (Pneumonia)",
                "benchmark": "RSNA lung-opacity annotations / pediatric CXR (different populations and reference labels; not integrated)",
                "scanner_specs": "High-kV thoracic radiography",
                "key_biomarkers": "Dense alveolar consolidation, air bronchograms, costophrenic angle integrity"
            },
            "melanoma": {
                "name": "Cutaneous Malignant Melanoma",
                "modality": "Dermatoscopy / High-Resolution Epiluminescence",
                "icd_11": "2C30 (Melanoma of skin)",
                "benchmark": "ISIC Archive (not integrated)",
                "scanner_specs": "Polarized dermatoscope with 10x magnification",
                "key_biomarkers": "ABCD criteria: Asymmetry, Border irregularity, Color variegation, Diameter >6mm"
            }
        }

    def generate_disease_vector(self, disease_key: str, is_positive: bool = True, seed: Optional[int] = None) -> np.ndarray:
        """
        Generate an artificial vector for a labelled demonstration context.
        The offsets do not encode biology and no calibration has been fitted.
        """
        rng = np.random.RandomState(seed) if seed is not None else self.rng

        bias = 0.65 if is_positive else -0.55
        noise = rng.randn(self.feature_dim) * 0.45

        # Disease-specific signature modulation
        disease_offsets = {
            "breast_cancer": 0.10,
            "tuberculosis": 0.20,
            "pneumonia": 0.05,
            "melanoma": 0.25
        }
        offset = disease_offsets.get(disease_key, 0.0)

        vec = noise + (bias + offset) * self.true_hyperplane
        return vec / (np.linalg.norm(vec) + 1e-9)

    def _generate_heterogeneous_partitions(self) -> Dict[int, Tuple[np.ndarray, np.ndarray]]:
        partitions = {}
        
        # Dirichlet distribution for label proportions across hospitals
        # Class 0: Benign, Class 1: Malignant
        proportions = self.rng.dirichlet([self.dirichlet_alpha, self.dirichlet_alpha], size=self.num_hospitals)

        for h_id in range(self.num_hospitals):
            scanner_idx = h_id % len(self.scanner_shifts)
            shift = self.scanner_shifts[scanner_idx]

            prop_malignant = proportions[h_id][1]
            n_malignant = int(self.samples_per_hospital * prop_malignant)
            n_benign = self.samples_per_hospital - n_malignant

            # Sample the artificial binary task, not a clinical embedding
            x_benign = self.rng.randn(n_benign, self.feature_dim) * 0.7 - 1.1 * self.true_hyperplane + shift
            y_benign = np.zeros(n_benign, dtype=int)

            x_malignant = self.rng.randn(n_malignant, self.feature_dim) * 0.7 + 1.1 * self.true_hyperplane + shift
            y_malignant = np.ones(n_malignant, dtype=int)

            X = np.vstack([x_benign, x_malignant])
            Y = np.concatenate([y_benign, y_malignant])

            # Shuffle
            perm = self.rng.permutation(len(Y))
            partitions[h_id] = (X[perm], Y[perm])

        return partitions

    def _generate_server_root_dataset(self, samples: int = 80) -> Tuple[np.ndarray, np.ndarray]:
        """Generate balanced reference-training vectors, not central-lab samples."""
        return self._generate_balanced_split(samples, np.zeros(self.feature_dim))

    def _generate_balanced_split(self, samples: int, shift: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        negative_count = samples // 2
        positive_count = samples - negative_count
        x_negative = self.rng.randn(negative_count, self.feature_dim) * 0.7 - 1.1 * self.true_hyperplane + shift
        x_positive = self.rng.randn(positive_count, self.feature_dim) * 0.7 + 1.1 * self.true_hyperplane + shift
        X = np.vstack([x_negative, x_positive])
        Y = np.r_[np.zeros(negative_count, dtype=int), np.ones(positive_count, dtype=int)]
        indices = self.rng.permutation(samples)
        return X[indices], Y[indices]

    def get_hospital_data(self, hospital_id: int) -> Tuple[np.ndarray, np.ndarray]:
        if hospital_id not in self.hospital_data:
            raise KeyError(f"Hospital ID {hospital_id} out of bounds (valid range: 0 to {self.num_hospitals - 1})")
        return self.hospital_data[hospital_id]

    def get_server_root_data(self) -> Tuple[np.ndarray, np.ndarray]:
        """Reference training data for FLTrust; never a test/evaluation set."""
        return self.root_dataset

    def get_hospital_validation_data(self, hospital_id: int) -> Tuple[np.ndarray, np.ndarray]:
        """Disjoint examples for candidate acceptance; never local training data."""
        if hospital_id not in self.validation_data:
            raise KeyError(f"Hospital ID {hospital_id} out of bounds")
        return self.validation_data[hospital_id]

    def get_server_evaluation_data(self) -> Tuple[np.ndarray, np.ndarray]:
        """Independent fixed monitoring set, not used to train or accept updates.

        Repeatedly observing this set is monitoring, not a final blinded clinical
        evaluation. A real deployment still needs an external patient/site split.
        """
        return self.evaluation_dataset

    def get_test_data(self) -> Tuple[np.ndarray, np.ndarray]:
        return self.get_server_evaluation_data()

