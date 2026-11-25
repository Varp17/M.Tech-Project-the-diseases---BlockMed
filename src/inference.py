"""Synthetic research inference and descriptive image inspection.

The NumPy MLP learns artificial Gaussian vectors, not labelled image features.
It cannot diagnose uploaded images or provide spatial model explanations.
"""
import io
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps
from src.models import NumPyOncologyClassifier


class ClinicalCopilotEngine:
    """Compatibility interface for a synthetic research demonstration."""
    MODEL_VERSION = "numpy-mlp-research-v1"
    EXPLANATION_REASON = "No spatial image model or model-derived attribution is available."
    IMAGE_ABSTENTION_REASON = (
        "No validated image model is installed. The research model was trained on "
        "synthetic Gaussian vectors, not labelled image features. Descriptive image "
        "statistics cannot be used as diagnostic inputs to that model."
    )

    def __init__(self, model: NumPyOncologyClassifier):
        self.model = model
        self.historical_cases = self._initialize_historical_memory_bank()

    def _initialize_historical_memory_bank(self) -> List[Dict[str, Any]]:
        """Fictional vectors demonstrating retrieval, never patient records."""
        rng = np.random.RandomState(42)
        cases = []
        for disease, modality in [("breast_cancer", "oncology"), ("tuberculosis", "pulmonary"),
                                  ("pneumonia", "pulmonary"), ("melanoma", "dermatology"),
                                  ("diabetic_ulcer", "dermatology"), ("metabolic", "cardiometabolic")]:
            for label in [0, 1]:
                cases.append({
                    "case_id": f"SYNTHETIC-{disease.upper()}-{label}",
                    "modality": modality, "disease_key": disease,
                    "center": "Fictional simulation center", "age": None,
                    "vector": rng.normal(0, 0.4, self.model.input_dim) + (0.1 if label else -0.1),
                    "diagnosis": f"Synthetic class {label} (no clinical diagnosis)",
                    "treatment": "Not applicable: this is a fictional feature vector.",
                    "outcome": "No patient or clinical outcome exists for this example.",
                })
        return cases

    def _validate_vector(self, feature_vector: np.ndarray) -> np.ndarray:
        feat = np.asarray(feature_vector, dtype=float).reshape(-1)
        if len(feat) != self.model.input_dim or not np.all(np.isfinite(feat)):
            raise ValueError(f"Expected {self.model.input_dim} finite feature values")
        return feat

    def find_similar_cases(self, feature_vector: np.ndarray, modality: str = "oncology",
                           disease: Optional[str] = None, top_k: int = 2) -> List[Dict[str, Any]]:
        """Cosine retrieval over synthetic examples; no clinical match probability."""
        feat = self._validate_vector(feature_vector)
        if top_k < 1:
            raise ValueError("top_k must be positive")
        candidates = [c for c in self.historical_cases
                      if (c["disease_key"] == disease if disease else c["modality"] == modality)]
        norm_feat = np.linalg.norm(feat)
        if norm_feat == 0:
            return []
        scored = []
        for case in candidates:
            cosine = float(np.clip(np.dot(feat, case["vector"]) / (norm_feat * np.linalg.norm(case["vector"])), -1, 1))
            scored.append({
                "case_id": case["case_id"], "hospital": case["center"], "modality": case["modality"],
                "disease_key": case["disease_key"], "age": case["age"],
                "cosine_similarity": cosine, "similarity_score_percent": round((cosine + 1) * 50, 1),
                "similarity_interpretation": "Rescaled cosine distance; not a probability of diagnosis or outcome.",
                "historical_diagnosis": case["diagnosis"], "treatment_administered": case["treatment"],
                "confirmed_clinical_outcome": case["outcome"],
                "source": "synthetic_demo", "is_synthetic": True, "clinical_use": False,
            })
        scored.sort(key=lambda item: item["cosine_similarity"], reverse=True)
        return scored[:top_k]

    def _common_metadata(self) -> Dict[str, Any]:
        return {
            "clinical_use": False, "calibrated": False, "model_version": self.MODEL_VERSION,
            "grad_cam_heatmap_b64": None, "explanation_status": "unavailable",
            "explanation_reason": self.EXPLANATION_REASON,
        }

    def predict_biopsy_features(self, feature_vector: np.ndarray, modality: str = "oncology",
                               disease: Optional[str] = None) -> Dict[str, Any]:
        """Score synthetic experimental vectors with explicit provenance."""
        feat = self._validate_vector(feature_vector)
        _, probabilities = self.model.forward(feat.reshape(1, -1))
        prob = float(probabilities[0, 0])
        positive = prob >= 0.5
        return {
            **self._common_metadata(), "prediction": f"SYNTHETIC CLASS {int(positive)}",
            "prediction_status": "simulation_only", "abstained": False, "is_positive": positive,
            "modality": modality, "disease": disease or modality,
            "synthetic_class_probability_percent": round(prob * 100, 2),
            "malignancy_probability": None,
            "confidence_percent": round(max(prob, 1 - prob) * 100, 1),
            "score_interpretation": "Uncalibrated synthetic class score; not diagnostic confidence.",
            "risk_tier": "Research simulation only",
            "clinical_recommendation": "This synthetic experiment cannot support clinical decisions.",
            "similar_historical_cases": self.find_similar_cases(feat, modality, disease),
            "student_study_notes": (
                "This model distinguishes two artificial Gaussian feature distributions. "
                "Changing a disease label changes the example context, not the trained task. "
                "Clinical validation requires labelled patient data, independent sites, "
                "calibration and a documented intended use."
            ),
            "data_source": "synthetic_gaussian_features",
            "provenance": {"synthetic": True, "training_data": "Artificial Gaussian vectors; no patient images",
                           "validated_diseases": [], "image_model_available": False},
        }

    def generate_synthetic_heatmap(self, feature_vector: np.ndarray, is_positive: bool,
                                   modality: str = "oncology", disease: Optional[str] = None) -> None:
        """Deprecated compatibility method: no fabricated Grad-CAM is returned."""
        return None

    def extract_features_from_image(self, image_bytes: bytes, modality: str = "oncology") -> Tuple[np.ndarray, None, Dict[str, Any]]:
        """Return descriptive statistics without a diagnosis or attribution.

        EXIF is absent from the derived JSON. This does not claim legal compliance
        or removal of patient identifiers burned into the image pixels.
        """
        with Image.open(io.BytesIO(image_bytes)) as source:
            original_size = source.size
            if original_size[0] * original_size[1] > 16_000_000:
                raise ValueError("Image exceeds the 16 megapixel processing limit")
            if source.format not in {"JPEG", "PNG", "WEBP", "BMP", "TIFF"}:
                raise ValueError("Unsupported image format")
            source_format = source.format
            img = ImageOps.exif_transpose(source).convert("RGB")
            resized = ImageOps.contain(img, (224, 224), Image.Resampling.BILINEAR)
            canvas = Image.new("RGB", (224, 224))
            canvas.paste(resized, ((224 - resized.width) // 2, (224 - resized.height) // 2))
        arr = np.asarray(canvas, dtype=np.float32) / 255
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        gray = 0.2989 * r + 0.5870 * g + 0.1140 * b
        gx, gy = np.abs(np.diff(gray, axis=1)), np.abs(np.diff(gray, axis=0))
        color_features = [float(op(channel)) for op in [np.mean, np.std, np.median] for channel in [r, g, b]]
        color_features += [float(np.percentile(channel, p)) for p in [10, 90] for channel in [r, g, b]]
        color_features += [float(np.mean(-np.log(np.clip(gray, 1e-6, 1))))]
        texture_features = [float(op(gradient)) for op in [np.mean, np.std, np.max] for gradient in [gx, gy]]
        texture_features += [float(np.percentile(gray, p)) for p in [10, 25, 50, 75, 90]]
        texture_features += [float(np.mean(gray < 0.2)), float(np.mean(gray > 0.8)),
                             float(np.std(gray)), float(np.mean(gx * gx)), float(np.mean(gy * gy))]
        quadrants = [float(gray[row * 56:(row + 1) * 56, col * 56:(col + 1) * 56].mean())
                     for row in range(4) for col in range(4)]
        dark = gray < (float(gray.mean()) - 0.5 * float(gray.std()))
        spatial = [float(part.mean()) for part in np.array_split(dark, 8, axis=0)]
        spatial += [float(part.mean()) for part in np.array_split(dark, 8, axis=1)]
        features = np.asarray(color_features + texture_features + quadrants + spatial, dtype=np.float32)
        features /= np.linalg.norm(features) + 1e-9
        optical_density = -np.log(np.clip(gray, 1e-6, 1))
        metadata = {
            "original_width": original_size[0], "original_height": original_size[1],
            "source_format": source_format, "processed_resolution": "224x224", "processed_size": [224, 224],
            "aspect_ratio_preserved": True, "exif_stripped": True, "exif_scrubbed": True,
            "privacy_note": "Derived statistics omit EXIF; pixel identifiers are not inspected or de-identified.",
            "feature_schema": "descriptive_image_statistics_v1", "diagnostic_features": False,
            "mean_optical_density": round(float(optical_density.mean()), 3),
            "optical_density_std": round(float(optical_density.std()), 3),
            "gradient_energy": round(float((np.mean(gx * gx) + np.mean(gy * gy)) / 2), 4),
            "dark_pixel_fraction": round(float(dark.mean()), 4),
        }
        return features, None, metadata

    def predict_image_bytes(self, image_bytes: bytes, modality: str = "oncology",
                            disease: Optional[str] = None) -> Dict[str, Any]:
        """Inspect a decodable image and abstain from unsupported diagnosis."""
        features, _, metadata = self.extract_features_from_image(image_bytes, modality)
        return {
            **self._common_metadata(), "prediction": "ANALYSIS UNAVAILABLE",
            "prediction_status": "abstained", "abstained": True, "abstention_reason": self.IMAGE_ABSTENTION_REASON,
            "is_positive": None, "modality": modality, "disease": disease or modality,
            "malignancy_probability": None, "synthetic_class_probability_percent": None, "confidence_percent": None,
            "risk_tier": "Not assessed", "clinical_recommendation": "A qualified clinician must assess the original image.",
            "student_study_notes": "Only non-diagnostic image statistics were computed.",
            "similar_historical_cases": [], "features": features.tolist(), "image_metadata": metadata,
            "data_source": "uploaded_image_descriptive_statistics",
            "provenance": {"synthetic": False, "image_model_available": False, "validated_diseases": []},
        }
