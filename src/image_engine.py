"""Fail-closed optional image-model configuration for the research API."""

from copy import deepcopy
import logging
import math
import os
import threading

logger = logging.getLogger(__name__)

DISEASE_MODALITIES = {"breast_cancer": "oncology", "tuberculosis": "pulmonary",
                      "pneumonia": "pulmonary", "melanoma": "dermatology"}


class ConfiguredResearchImageEngine:
    def __init__(self, model=None, *, configured=False, reason=None):
        self._model = model
        self._configured = configured or model is not None
        self._reason = reason
        self._lock = threading.RLock()

    @classmethod
    def from_environment(cls):
        directory = os.environ.get("BLOCKMED_IMAGE_MODEL_DIR", "").strip()
        if not directory:
            return cls(reason="No research image-model bundle is configured.")
        try:
            # The normal startup path does not import PyTorch or image models.
            from src.image_model import ResearchImageModel
            return cls(ResearchImageModel.load(directory), configured=True)
        except Exception as error:
            logger.exception("Configured research image model is unavailable")
            return cls(configured=True, reason=f"Bundle verification or loading failed: {error}")

    def status(self):
        with self._lock:
            model = self._model
            return {"configured": self._configured, "available": model is not None,
                    "status": "available" if model else ("unavailable" if self._configured else "not_configured"),
                    "disease": model.disease if model else None, "model_id": model.model_id if model else None,
                    "clinical_use": False, "calibrated": False,
                    "purpose": "research_only", "reason": self._reason,
                    "training_source": model.manifest.get("training", {}).get("data_source") if model else None,
                    "input_scope": model.manifest.get("training", {}).get("scope", "Declared research image task; external generalization unverified") if model else None}

    def apply(self, content, report, *, modality, disease):
        """Keep image abstention unless one compatible verified bundle can score it."""
        with self._lock:
            model = self._model
            report["image_model"] = self.status()
            if model is None:
                if self._configured:
                    report["abstention_reason"] = self._reason
                return report
            if disease is None or disease != model.disease or DISEASE_MODALITIES.get(model.disease) != modality:
                report["abstention_reason"] = f"Select the configured model's disease ({model.disease}); this bundle cannot score another disease."
                return report
            try:
                probability = float(model.predict(content))
                if not math.isfinite(probability) or not 0 <= probability <= 1:
                    raise ValueError("Image model produced an invalid class score")
            except Exception as error:
                logger.exception("Research image prediction failed; disabling this bundle")
                self._reason = f"Research image prediction unavailable: {error}"
                self._model = None
                report["image_model"] = self.status()
                report["abstention_reason"] = self._reason
                return report
            positive = probability >= model.threshold
            report.update({
                "prediction": f"RESEARCH CLASS {int(positive)}", "prediction_status": "research_image_model",
                "abstained": False, "is_positive": positive, "clinical_use": False, "calibrated": False,
                "research_model_probability_percent": round(probability * 100, 4),
                "confidence_percent": None, "malignancy_probability": None,
                "synthetic_class_probability_percent": None, "classification_threshold": model.threshold,
                "model_version": model.model_id, "model_disease": model.disease,
                "score_interpretation": "Uncalibrated research score for reference label 1; not a diagnosis or diagnostic confidence.",
                "risk_tier": "Research model only; no clinical risk assessment",
                "clinical_recommendation": "This research baseline is not clinically validated and cannot support clinical decisions.",
                "data_source": "uploaded_image_research_model",
                "explanation_reason": "This research baseline has no model-derived spatial explanation enabled.",
                "provenance": {"synthetic": False, "image_model_available": True, "validated_diseases": [],
                               "model_id": model.model_id, "disease": model.disease,
                               "weights_sha256": model.manifest["weights_sha256"],
                               "preprocessing": deepcopy(model.manifest["preprocessing"]),
                               "training": deepcopy(model.manifest.get("training", {})),
                               "purpose": "research_only", "clinical_use": False, "calibrated": False},
            })
            explain = getattr(model, "explain", None)
            if callable(explain):
                try:
                    explanation = explain(content, positive=positive)
                    report["explanation"] = explanation
                    if explanation.get("available"):
                        report["grad_cam_heatmap_b64"] = explanation["overlay_b64"]
                        report["explanation_status"] = "available"
                        report["explanation_reason"] = explanation["limitations"]
                except (ValueError, RuntimeError, OSError):
                    # Attribution failure does not manufacture a visualization
                    # or erase a valid, separately computed research score.
                    report["explanation_reason"] = "Model-derived attribution was unavailable for this input."
            report.pop("abstention_reason", None)
            return report
