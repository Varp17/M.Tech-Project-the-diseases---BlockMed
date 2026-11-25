"""API behavior for real aggregation, abstention and adversarial inputs."""
import hashlib
import io
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from src import server


@pytest.fixture
def client():
    with TestClient(server.app) as instance:
        yield instance


def test_status_reports_held_out_metrics_and_capabilities(client):
    response = client.get('/api/status').json()
    assert response['evaluation_scope'] == 'held_out_synthetic_test'
    assert response['evaluation_samples'] == len(server.eval_Y)
    assert response['clinical_use_validated'] is False
    assert response['blockchain_connected'] is False
    assert response['evaluation']['sample_count'] == len(server.eval_Y)
    assert response['diagnostic_accuracy_percent'] == round(server.global_model.evaluate(server.eval_X, server.eval_Y)['accuracy'] * 100, 2)


def test_attack_does_not_corrupt_candidate_outside_aggregator(client, monkeypatch):
    client.post('/api/reset')
    before = {k: v.copy() for k, v in server.global_model.weights.items()}
    monkeypatch.setattr(server.fltrust, 'aggregate', lambda updates, reference: ({k: np.zeros_like(v) for k, v in reference.items()}, [1.] * len(updates)))
    response = client.post('/api/simulate-step', json={'inject_attack': True, 'attack_type': 'stealth_evasion'})
    assert response.status_code == 200
    assert response.json()['rollback_executed'] is False
    for key in before:
        np.testing.assert_array_equal(server.global_model.weights[key], before[key])
    assert response.json()['cumulative_slashed_eth'] == 0


def test_measured_degradation_rolls_back_without_blindly_penalizing_configured_nodes(client, monkeypatch):
    client.post('/api/reset')
    before = {k: v.copy() for k, v in server.global_model.weights.items()}
    def damage(updates, reference):
        update = {k: np.zeros_like(v) for k, v in reference.items()}
        update['W2'] = -2 * before['W2']
        update['b2'] = -20 - before['b2']
        return update, [1.] * len(updates)
    monkeypatch.setattr(server.fltrust, 'aggregate', damage)
    data = client.post('/api/simulate-step', json={'inject_attack': False}).json()
    assert data['rollback_executed'] is True
    assert data['candidate_validation_accuracy'] < 0.7
    for key in before:
        np.testing.assert_array_equal(server.global_model.weights[key], before[key])
    assert data['quarantined_hospitals'] == []
    assert data['cumulative_slashed_eth'] == 0


def test_reset_rebinds_copilot_and_preserves_prior_run(client):
    old_model, old_directory = server.global_model, server.checkpoint_mgr.checkpoint_dir
    assert client.post('/api/reset').status_code == 200
    assert server.copilot.model is server.global_model
    assert server.global_model is not old_model
    assert server.checkpoint_mgr.checkpoint_dir != old_directory
    from pathlib import Path
    assert Path(old_directory).is_dir()


@pytest.mark.parametrize('payload', [{'inject_attack': 'false'}, {'attack_type': 'unknown'}, ['attack']])
def test_simulation_payload_rejected_without_training(client, payload):
    before = server.sim_state['current_round']
    assert client.post('/api/simulate-step', json=payload).status_code == 422
    assert server.sim_state['current_round'] == before


@pytest.mark.parametrize('endpoint', ['/api/predict', '/api/similar-cases'])
def test_unknown_or_mismatched_disease_rejected(client, endpoint):
    assert client.post(endpoint, json={'features': [0.1] * 64, 'modality': 'pulmonary', 'disease': 'melanoma'}).status_code == 400
    assert client.post(endpoint, json={'features': [0.1] * 64, 'modality': 'made_up'}).status_code == 400


def test_upload_limits_actual_decode_and_pdf_handling(client, monkeypatch):
    monkeypatch.setattr(server, 'MAX_UPLOAD_BYTES', 64)
    assert client.post('/api/predict-image', files={'file': ('large.png', b'x' * 65, 'image/png')}).status_code == 413
    assert client.post('/api/predict-image', files={'file': ('false.png', b'not an image', 'image/png')}).status_code == 400
    assert client.post('/api/classify-document-type', files={'file': ('report.pdf', b'%PDF-1.4', 'application/pdf')}).status_code == 415


def test_valid_image_abstains_and_hash_identifies_exact_content(client):
    stream = io.BytesIO()
    Image.new('RGB', (24, 30), (100, 50, 20)).save(stream, format='PNG')
    content = stream.getvalue()
    result = client.post('/api/predict-image', files={'file': ('sample.png', content, 'image/png')}).json()
    assert result['abstained'] is True
    assert result['confidence_percent'] is None
    assert result['grad_cam_heatmap_b64'] is None
    assert result['image_metadata']['sha256'] == hashlib.sha256(content).hexdigest()
    assert result['similar_historical_cases'] == []


def test_synthetic_prediction_is_versioned_with_same_snapshot_as_status(client):
    status = client.get('/api/status').json()
    report = client.post('/api/predict', json={'features': [0.1] * 64}).json()
    assert report['model_state_hash'] == status['model_state_hash']
    assert report['model_round'] == status['model_round']
    assert report['provenance']['model_state_hash'] == report['model_state_hash']


def test_unbuilt_dashboard_is_truthful_and_legacy_ui_is_unserved(client, tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'FRONTEND_DIST', str(tmp_path / 'missing-dist'))
    response = client.get('/')
    assert response.status_code == 503
    assert 'dashboard build required' in response.text
    assert 'python start.py' in response.text
    assert client.get('/static/index.html').status_code == 404


def test_bootstrap_selection_uses_validation_without_test_feedback(client):
    metadata = client.get('/api/status').json()['bootstrap']
    assert 1 <= metadata['selected_round'] <= metadata['executed_rounds'] <= 40
    assert metadata['test_used_for_selection'] is False
    assert metadata['selection_scope'] == 'hospital_validation_sites_6_9'
