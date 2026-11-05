"""
Unit tests for ClinicalCopilotEngine:
Multi-modal inference, case memory matching, and Grad-CAM saliency generation.
"""

import numpy as np
import pytest
from src.inference import ClinicalCopilotEngine
from src.models import NumPyOncologyClassifier

def test_copilot_case_memory_matching():
    model = NumPyOncologyClassifier(seed=42)
    copilot = ClinicalCopilotEngine(model)
    query_vec = np.random.randn(64)

    # Test case matching for oncology
    matches_onc = copilot.find_similar_cases(query_vec, modality="oncology", top_k=2)
    assert len(matches_onc) == 2
    assert matches_onc[0]["modality"] == "oncology"
    assert 0.0 <= matches_onc[0]["similarity_score_percent"] <= 100.0

    # Test case matching for pulmonary
    matches_pulm = copilot.find_similar_cases(query_vec, modality="pulmonary", top_k=2)
    assert len(matches_pulm) == 2
    assert matches_pulm[0]["modality"] == "pulmonary"

def test_copilot_multi_modal_prediction():
    model = NumPyOncologyClassifier(seed=42)
    copilot = ClinicalCopilotEngine(model)
    vec = np.random.randn(64)

    for mod in ["oncology", "pulmonary", "dermatology", "cardiometabolic"]:
        rep = copilot.predict_biopsy_features(vec, modality=mod)
        assert "prediction" in rep
        assert rep["modality"] == mod
        assert "confidence_percent" in rep
        assert "risk_tier" in rep
        assert "clinical_recommendation" in rep
        assert len(rep["similar_historical_cases"]) > 0
        assert "student_study_notes" in rep

def test_grad_cam_heatmap_generation():
    model = NumPyOncologyClassifier(seed=42)
    copilot = ClinicalCopilotEngine(model)
    vec = np.random.randn(64)

    for mod in ["oncology", "pulmonary", "dermatology", "cardiometabolic"]:
        b64_img = copilot.generate_synthetic_heatmap(vec, is_positive=True, modality=mod)
        assert b64_img.startswith("data:image/png;base64,")
        assert len(b64_img) > 1000

def test_copilot_five_finalized_diseases():
    """Validates the 5 finalized disease modalities in Clinical AI Copilot."""
    model = NumPyOncologyClassifier(seed=42)
    copilot = ClinicalCopilotEngine(model)
    vec = np.random.randn(64)

    finalized_diseases = [
        "breast_cancer",
        "tuberculosis",
        "pneumonia",
        "melanoma",
        "diabetic_ulcer"
    ]

    for d in finalized_diseases:
        rep = copilot.predict_biopsy_features(vec, disease=d)
        assert rep["disease"] == d
        assert "prediction" in rep
        assert "risk_tier" in rep
        assert "clinical_recommendation" in rep
        assert len(rep["student_study_notes"]) > 10
        assert len(rep["similar_historical_cases"]) > 0

        # Verify Grad-CAM tailored heatmaps
        b64_img = copilot.generate_synthetic_heatmap(vec, is_positive=True, disease=d)
        assert b64_img.startswith("data:image/png;base64,")

        # Verify historical case retrieval
        similar = copilot.find_similar_cases(vec, disease=d, top_k=2)
        assert len(similar) >= 1
        assert similar[0]["disease_key"] == d
