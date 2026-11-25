"""Inference contract: synthetic scores are labelled and uploaded images abstain."""
import io
import numpy as np
import pytest
from PIL import Image
from src.inference import ClinicalCopilotEngine
from src.models import NumPyOncologyClassifier


def test_synthetic_predictions_do_not_claim_disease_specific_training():
    engine = ClinicalCopilotEngine(NumPyOncologyClassifier())
    features = np.linspace(-1, 1, 64)
    reports = [engine.predict_biopsy_features(features, disease=disease)
               for disease in ["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]]
    assert len({report["synthetic_class_probability_percent"] for report in reports}) == 1
    for report in reports:
        assert report["prediction_status"] == "simulation_only"
        assert report["clinical_use"] is False
        assert report["calibrated"] is False
        assert report["malignancy_probability"] is None
        assert report["provenance"]["synthetic"] is True
        assert report["provenance"]["validated_diseases"] == []
        assert report["grad_cam_heatmap_b64"] is None
        assert report["explanation_status"] == "unavailable"
        assert report["prediction"].startswith("SYNTHETIC CLASS")


def test_synthetic_retrieval_has_no_fabricated_patient_authority():
    engine = ClinicalCopilotEngine(NumPyOncologyClassifier())
    matches = engine.find_similar_cases(engine.historical_cases[0]["vector"], disease="breast_cancer")
    assert len(matches) == 2
    assert matches[0]["cosine_similarity"] == pytest.approx(1)
    assert matches[0]["case_id"].startswith("SYNTHETIC-")
    assert all(case["is_synthetic"] and case["source"] == "synthetic_demo" for case in matches)
    assert all(case["hospital"] == "Fictional simulation center" for case in matches)
    assert engine.find_similar_cases(np.zeros(64)) == []
    assert engine.find_similar_cases(np.ones(64), disease="unknown") == []


def test_uploaded_image_never_calls_synthetic_model(monkeypatch):
    engine = ClinicalCopilotEngine(NumPyOncologyClassifier())
    def unexpected_forward(*args):
        raise AssertionError("Unsupported images must never reach the synthetic classifier")
    monkeypatch.setattr(engine.model, "forward", unexpected_forward)
    image = Image.new("RGB", (400, 200), (50, 100, 150))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    report = engine.predict_image_bytes(buffer.getvalue(), modality="pulmonary", disease="tuberculosis")
    assert report["abstained"] is True
    assert report["prediction_status"] == "abstained"
    assert report["is_positive"] is None
    assert report["confidence_percent"] is None
    assert report["malignancy_probability"] is None
    assert report["grad_cam_heatmap_b64"] is None
    assert report["similar_historical_cases"] == []
    assert len(report["features"]) == 64
    assert np.isfinite(report["features"]).all()
    assert report["image_metadata"]["aspect_ratio_preserved"] is True
    assert report["image_metadata"]["diagnostic_features"] is False
    assert "disha_hipaa_sanitized" not in report["image_metadata"]


def test_research_inference_rejects_invalid_vectors_and_images():
    engine = ClinicalCopilotEngine(NumPyOncologyClassifier())
    for vector in [np.ones(63), np.full(64, np.nan), np.full(64, np.inf)]:
        with pytest.raises(ValueError):
            engine.predict_biopsy_features(vector)
    with pytest.raises((ValueError, OSError)):
        engine.predict_image_bytes(b"not an image")
    assert engine.generate_synthetic_heatmap(np.ones(64), True) is None
