"""A fresh server interpreter resumes committed weights, round state and audit."""
import json
import os
import subprocess
import sys
from pathlib import Path


def test_server_resumes_committed_run_in_fresh_interpreter(tmp_path):
    environment = dict(os.environ, BLOCKMED_CHECKPOINT_DIR=str(tmp_path / 'runs'), BLOCKMED_DB_PATH=str(tmp_path / 'annotations.sqlite3'))
    setup = '''
import json
from src import server
result = server.execute_simulation_step(server.SimulationStepRequest(inject_attack=False))
print(json.dumps({'round': server.sim_state['current_round'], 'hash': server.checkpoint_mgr.latest_verified_hash,
                  'event_count': len(server.sim_state['recent_events']), 'weight_sum': sum(float(w.sum()) for w in server.global_model.weights.values())}))
'''
    inspect = '''
import json
from src import server
print(json.dumps({'round': server.sim_state['current_round'], 'hash': server.checkpoint_mgr.latest_verified_hash,
                  'event_count': len(server.sim_state['recent_events']), 'weight_sum': sum(float(w.sum()) for w in server.global_model.weights.values())}))
'''
    def run(code):
        result = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1], env=environment,
                                text=True, capture_output=True, timeout=30, check=True)
        return json.loads(result.stdout.strip().splitlines()[-1])
    before, after = run(setup), run(inspect)
    assert before == after
    assert before['round'] == 2
    assert before['event_count'] == 2


def test_uncommitted_certification_does_not_replace_committed_runtime_pair(tmp_path):
    environment = dict(os.environ, BLOCKMED_CHECKPOINT_DIR=str(tmp_path / 'runs'), BLOCKMED_DB_PATH=str(tmp_path / 'annotations.sqlite3'))
    prepare = '''
import json
from src import server
server.sim_state['quarantined_hospitals'] = [2]
server.sim_state['quarantine_until'] = {'2': 8}
server.sim_state['active_hospitals'] = 9
server.sim_state['recent_events'].append({'round': 0, 'type': 'EXAMPLE', 'text': 'must survive'})
server.persist_runtime()
committed = server.checkpoint_mgr.latest_verified_hash
weights = {key: value + 0.123 for key, value in server.global_model.weights.items()}
orphan = server.checkpoint_mgr.save_checkpoint(1, weights, {'example': 'crash before runtime commit'})
server.checkpoint_mgr.certify_checkpoint(orphan.state_hash)
print(json.dumps({'committed': committed, 'orphan': orphan.state_hash,
                  'weight_sum': sum(float(w.sum()) for w in server.global_model.weights.values())}))
'''
    recover = '''
import json
from src import server
print(json.dumps({'active': server.checkpoint_mgr.latest_verified_hash, 'state': server.sim_state,
                  'weight_sum': sum(float(w.sum()) for w in server.global_model.weights.values()),
                  'audit': server.checkpoint_mgr.verified_history}))
'''
    def run(code):
        result = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1], env=environment,
                                text=True, capture_output=True, timeout=30, check=True)
        return json.loads(result.stdout.strip().splitlines()[-1])
    before, after = run(prepare), run(recover)
    assert after['active'] == before['committed']
    assert after['weight_sum'] == before['weight_sum']
    assert after['state']['current_round'] == 1
    assert after['state']['quarantined_hospitals'] == [2]
    assert after['state']['recent_events'][-1]['text'] == 'must survive'
    orphan = next(row for row in after['audit'] if row['state_hash'] == before['orphan'])
    assert orphan['active_lineage'] is False
