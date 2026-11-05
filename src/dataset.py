"""
Oncology Dataset & Heterogeneous Multi-Hospital Partitioner
Generates multi-center histopathology feature distributions with simulated
scanner stain shifts (Hamamatsu, Aperio, Philips) and Dirichlet non-IID partitioning.
"""

import numpy as np
from typing import Dict, List, Tuple, Any, Optional

class OncologyHospitalDataset:
    """
    Simulates multi-center histopathology datasets with physical scanner domain shifts:
    - Scanner 0 (Center A - Hamamatsu): High luminance, pink-dominant H&E stain profile
    - Scanner 1 (Center B - Aperio): Standard contrast, balanced purple/pink
    - Scanner 2 (Center C - Philips): Darker chromatin absorption, deep purple hematoxylin
    """
    def __init__(
        self,
        num_hospitals: int = 10,
        samples_per_hospital: int = 200,
        feature_dim: int = 64,
        dirichlet_alpha: float = 0.5,
        seed: int = 42
    ):
        self.num_hospitals = num_hospitals
        self.samples_per_hospital = samples_per_hospital
        self.feature_dim = feature_dim
        self.dirichlet_alpha = dirichlet_alpha
        np.random.seed(seed)

        # Base cancer diagnostic hyperplane
        self.true_hyperplane = np.random.randn(feature_dim)
        self.true_hyperplane /= np.linalg.norm(self.true_hyperplane)

        # Scanner shifts (stain domain shifts in feature space)
        self.scanner_shifts = [
            np.random.normal(0.15, 0.05, size=feature_dim),  # Scanner 0
            np.zeros(feature_dim),                           # Scanner 1 (Baseline reference)
            np.random.normal(-0.15, 0.05, size=feature_dim)  # Scanner 2
        ]

        self.hospital_data = self._generate_heterogeneous_partitions()
        self.root_dataset = self._generate_server_root_dataset(samples=80)
        self.disease_catalog = self._initialize_disease_catalog()

    def _initialize_disease_catalog(self) -> Dict[str, Dict[str, Any]]:
        """Initializes the official 5 finalized clinical disease modalities for Indian Healthcare."""
        return {
            "breast_cancer": {
                "name": "Invasive Breast Carcinoma (IDC vs. Fibroadenoma)",
                "modality": "Histopathology (Microscopic Biopsy H&E)",
                "icd_11": "2C61 (Invasive carcinoma of breast)",
                "benchmark": "BreakHis (7,909 images) & Camelyon17-WILDS",
                "scanner_specs": "Hamamatsu NanoZoomer & Aperio AT2 (40x-400x)",
                "key_biomarkers": "Nuclear pleomorphism, hyperchromatic crowding, mitotic index, tubule architecture"
            },
            "tuberculosis": {
                "name": "Pulmonary Tuberculosis (Apical Cavitary TB)",
                "modality": "Digital Chest Radiography (CXR PA View)",
                "icd_11": "1B10 (Respiratory tuberculosis)",
                "benchmark": "NIH ChestX-ray14 & Shenzhen / Montgomery TB Sets",
                "scanner_specs": "Flat-panel digital detector PA projection",
                "key_biomarkers": "Apical cavitary infiltrates, nodular consolidation, pleural blunting"
            },
            "pneumonia": {
                "name": "Bacterial Lobar Pneumonia vs. Viral Infiltrate",
                "modality": "Digital Chest Radiography (CXR PA View)",
                "icd_11": "CA40 (Pneumonia)",
                "benchmark": "RSNA Pneumonia Challenge & Kermany Pediatric CXR",
                "scanner_specs": "High-kV thoracic radiography",
                "key_biomarkers": "Dense alveolar consolidation, air bronchograms, costophrenic angle integrity"
            },
            "melanoma": {
                "name": "Cutaneous Malignant Melanoma",
                "modality": "Dermatoscopy / High-Resolution Epiluminescence",
                "icd_11": "2C30 (Melanoma of skin)",
                "benchmark": "ISIC Archive (International Skin Imaging Collaboration)",
                "scanner_specs": "Polarized dermatoscope with 10x magnification",
                "key_biomarkers": "ABCD criteria: Asymmetry, Border irregularity, Color variegation, Diameter >6mm"
            },
            "diabetic_ulcer": {
                "name": "Diabetic Foot Ulceration & Tissue Necrosis",
                "modality": "Clinical Macroscopic Photography & Metabolic Panel",
                "icd_11": "BD54 (Diabetic foot ulcer)",
                "benchmark": "MICCAI DFU Challenge & Medetec Wound Repository",
                "scanner_specs": "Standardized clinical photography with wound ruler",
                "key_biomarkers": "Granulation ratio, peripheral callous rim, necrotic depth, HbA1c elevation"
            }
        }

    def generate_disease_vector(self, disease_key: str, is_positive: bool = True, seed: Optional[int] = None) -> np.ndarray:
        """
        Generates a calibrated 64-dimensional feature vector for any of the 5 finalized diseases.
        Incorporates specific biological variance and directional alignment with diagnostic hyperplane.
        """
        if seed is not None:
            np.random.seed(seed)

        bias = 0.65 if is_positive else -0.55
        noise = np.random.randn(self.feature_dim) * 0.45

        # Disease-specific signature modulation
        disease_offsets = {
            "breast_cancer": 0.10,
            "tuberculosis": 0.20,
            "pneumonia": 0.05,
            "melanoma": 0.25,
            "diabetic_ulcer": -0.10
        }
        offset = disease_offsets.get(disease_key, 0.0)

        vec = noise + (bias + offset) * self.true_hyperplane
        return vec / (np.linalg.norm(vec) + 1e-9)

    def _generate_heterogeneous_partitions(self) -> Dict[int, Tuple[np.ndarray, np.ndarray]]:
        partitions = {}
        
        # Dirichlet distribution for label proportions across hospitals
        # Class 0: Benign, Class 1: Malignant
        proportions = np.random.dirichlet([self.dirichlet_alpha, self.dirichlet_alpha], size=self.num_hospitals)

        for h_id in range(self.num_hospitals):
            scanner_idx = h_id % len(self.scanner_shifts)
            shift = self.scanner_shifts[scanner_idx]

            prop_malignant = proportions[h_id][1]
            n_malignant = int(self.samples_per_hospital * prop_malignant)
            n_benign = self.samples_per_hospital - n_malignant

            # Sample latent features
            x_benign = np.random.randn(n_benign, self.feature_dim) * 0.8 - 0.5 * self.true_hyperplane + shift
            y_benign = np.zeros(n_benign, dtype=int)

            x_malignant = np.random.randn(n_malignant, self.feature_dim) * 0.8 + 0.5 * self.true_hyperplane + shift
            y_malignant = np.ones(n_malignant, dtype=int)

            X = np.vstack([x_benign, x_malignant])
            Y = np.concatenate([y_benign, y_malignant])

            # Shuffle
            perm = np.random.permutation(len(Y))
            partitions[h_id] = (X[perm], Y[perm])

        return partitions

    def _generate_server_root_dataset(self, samples: int = 80) -> Tuple[np.ndarray, np.ndarray]:
        """Generates a small, clean, balanced root dataset collected at the central lab (Scanner 1)."""
        n_half = samples // 2
        x_benign = np.random.randn(n_half, self.feature_dim) * 0.8 - 0.5 * self.true_hyperplane
        y_benign = np.zeros(n_half, dtype=int)

        x_malignant = np.random.randn(n_half, self.feature_dim) * 0.8 + 0.5 * self.true_hyperplane
        y_malignant = np.ones(n_half, dtype=int)

        X = np.vstack([x_benign, x_malignant])
        Y = np.concatenate([y_benign, y_malignant])
        perm = np.random.permutation(len(Y))
        return X[perm], Y[perm]

    def get_hospital_data(self, hospital_id: int) -> Tuple[np.ndarray, np.ndarray]:
        if hospital_id not in self.hospital_data:
            raise KeyError(f"Hospital ID {hospital_id} out of bounds (valid range: 0 to {self.num_hospitals - 1})")
        return self.hospital_data[hospital_id]

    def get_server_root_data(self) -> Tuple[np.ndarray, np.ndarray]:
        return self.root_dataset

