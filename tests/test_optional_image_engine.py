"""Optional research artifacts may score only their configured disease."""
import hashlib
import io
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from src import server
from src.image_engine import ConfiguredResearchImageEngine


def image_bytes():
    stream = io.BytesIO()
    Image.new('RGB', (24, 24), (90, 120, 80)).save(stream, format='PNG')
    return stream.getvalue()


def stub_model(probability=0.8):
    calls = []
    def predict(content):
        calls.append(content)
        return probability
    model = SimpleNamespace(disease='melanoma', model_id='fixture-research-model-id', threshold=0.6,
                            manifest={'weights_sha256': 'a' * 64, 'preprocessing': {'schema': 'fixture_only'},
                                      'training': {'source': 'test_stub_not_real_training'}}, predict=predict)
    return model, calls


def test_configured_invalid_bundle_is_unavailable_with_clear_reason(monkeypatch, caplog):
    class FakeLoader:
        @classmethod
        def load(cls, directory):
            raise ValueError('weights SHA-256 mismatch')
    monkeypatch.setenv('BLOCKMED_IMAGE_MODEL_DIR', 'fixture-invalid-bundle')
    monkeypatch.setitem(sys.modules, 'src.image_model', SimpleNamespace(ResearchImageModel=FakeLoader))
    engine = ConfiguredResearchImageEngine.from_environment()
    assert engine.status()['configured'] is True
    assert engine.status()['available'] is False
    assert 'SHA-256 mismatch' in engine.status()['reason']
    assert 'research image model is unavailable' in caplog.text


def test_unconfigured_engine_preserves_image_abstention(monkeypatch):
    monkeypatch.delenv('BLOCKMED_IMAGE_MODEL_DIR', raising=False)
    engine = ConfiguredResearchImageEngine.from_environment()
    assert engine.status()['status'] == 'not_configured'
    content = image_bytes()
    base = server.copilot.predict_image_bytes(content, modality='dermatology', disease='melanoma')
    result = engine.apply(content, base, modality='dermatology', disease='melanoma')
    assert result['abstained'] is True
    assert result['confidence_percent'] is None
    assert 'research_model_probability_percent' not in result


def test_matching_research_model_scores_without_clinical_or_explanation_claims(monkeypatch):
    model, calls = stub_model()
    engine = ConfiguredResearchImageEngine(model)
    monkeypatch.setattr(server, 'research_image_engine', engine)
    content = image_bytes()
    with TestClient(server.app) as client:
        capability = client.get('/api/status').json()['image_model']
        result = client.post('/api/predict-image', data={'modality': 'dermatology', 'disease': 'melanoma'},
                             files={'file': ('sample.png', content, 'image/png')}).json()
    assert capability['available'] is True
    assert result['prediction_status'] == 'research_image_model'
    assert result['research_model_probability_percent'] == 80
    assert result['classification_threshold'] == 0.6
    assert result['confidence_percent'] is None and result['malignancy_probability'] is None
    assert result['clinical_use'] is False and result['calibrated'] is False
    assert result['grad_cam_heatmap_b64'] is None
    assert result['similar_historical_cases'] == []
    assert result['model_version'] == model.model_id
    assert result['provenance']['weights_sha256'] == 'a' * 64
    assert result['image_metadata']['sha256'] == hashlib.sha256(content).hexdigest()
    assert len(calls) == 1


@pytest.mark.parametrize('modality,disease', [('oncology', 'breast_cancer'), ('dermatology', None)])
def test_model_never_scores_missing_or_another_disease(modality, disease):
    model, calls = stub_model()
    content = image_bytes()
    base = server.copilot.predict_image_bytes(content, modality=modality, disease=disease)
    result = ConfiguredResearchImageEngine(model).apply(content, base, modality=modality, disease=disease)
    assert result['abstained'] is True
    assert 'configured model' in result['abstention_reason']
    assert calls == []


def test_nonfinite_model_output_disables_bundle_and_abstains():
    model, _ = stub_model(float('nan'))
    content = image_bytes()
    base = server.copilot.predict_image_bytes(content, modality='dermatology', disease='melanoma')
    engine = ConfiguredResearchImageEngine(model)
    result = engine.apply(content, base, modality='dermatology', disease='melanoma')
    assert result['abstained'] is True
    assert result['confidence_percent'] is None
    assert engine.status()['available'] is False
    assert 'invalid class score' in result['abstention_reason']
