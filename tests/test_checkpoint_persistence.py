"""Recovery and integrity guarantees that metadata-only receipts could not provide."""
import json
import numpy as np
import pytest
from src.checkpoint import CheckpointManager


def test_weights_and_certification_survive_restart(tmp_path):
    manager = CheckpointManager(tmp_path)
    original = {'W': np.array([[1., 2.]]), 'b': np.array([0.5])}
    record = manager.save_checkpoint(0, original, {'scope': 'synthetic'})
    manager.certify_checkpoint(record.state_hash)
    manager.save_runtime_state({'current_round': 3, 'quarantined_hospitals': [2]})
    original['W'][0, 0] = 999
    reloaded = CheckpointManager(tmp_path)
    restored = reloaded.rollback_to_latest_verified()
    np.testing.assert_array_equal(restored.state_dict['W'], [[1., 2.]])
    assert restored.status == 'VERIFIED'
    assert reloaded.latest_verified_hash == record.state_hash
    assert reloaded.load_runtime_state()['current_round'] == 3
    with pytest.raises(ValueError):
        restored.state_dict['W'][0, 0] = 0


def test_lineage_skips_rejected_rounds_and_detects_disk_corruption(tmp_path):
    manager = CheckpointManager(tmp_path)
    genesis = manager.save_checkpoint(0, {'W': np.array([1.])})
    manager.certify_checkpoint(genesis.state_hash)
    manager.save_checkpoint(1, {'W': np.array([-99.])})
    accepted = manager.save_checkpoint(2, {'W': np.array([2.])})
    manager.certify_checkpoint(accepted.state_hash)
    assert accepted.parent_hash == genesis.state_hash
    assert manager.get_lineage(accepted.state_hash) == [accepted.state_hash, genesis.state_hash]
    disk_path = manager._path(accepted)
    payload = json.loads(disk_path.read_text())
    payload['parameters']['W']['values'] = [1000.]
    disk_path.write_text(json.dumps(payload))
    recovered = CheckpointManager(tmp_path)
    assert recovered.latest_verified_hash == genesis.state_hash
    assert recovered.recovery_errors


def test_hash_includes_shape_and_dtype():
    flat = {'W': np.array([1., 2.], dtype='float64')}
    shaped = {'W': np.array([[1., 2.]], dtype='float64')}
    assert CheckpointManager._compute_state_hash(flat) != CheckpointManager._compute_state_hash(shaped)


def test_atomic_failed_save_preserves_certified_state(tmp_path, monkeypatch):
    import src.checkpoint as module
    manager = CheckpointManager(tmp_path)
    record = manager.save_checkpoint(0, {'W': np.array([1.])})
    manager.certify_checkpoint(record.state_hash)
    def fail_replace(*args):
        raise OSError('simulated disk failure')
    monkeypatch.setattr(module.os, 'replace', fail_replace)
    with pytest.raises(OSError):
        manager.save_checkpoint(1, {'W': np.array([2.])})
    assert CheckpointManager(tmp_path).latest_verified_hash == record.state_hash
    assert len(manager.history) == 1
    assert not list(tmp_path.glob('*.tmp'))
