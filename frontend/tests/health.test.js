import test from 'node:test'
import assert from 'node:assert/strict'
import { healthRows } from '../src/health.js'

const snapshot = {
  registry: { connected: true, local_audit_mirror: true, latest_verified_round: 2, chain_id: 31337 },
  image_model: { available: true, disease: 'pneumonia' },
  image_intake: { total: 3, pending_review: 3, approved: 0, rejected: 0, withdrawn: 0, training_eligible: 0, validation_and_testing: 0, integrity_failures: 0, latest_dataset_version: null, training_ready: false, blocking_reasons: ['No approved training-eligible images available'], storage_ready: true },
  daemon: { daemon_active: true }, checkpoint_recovery_errors: 0,
  recent_events: [{ registry: { status: 'Unconfirmed' } }, { type: 'ROLLBACK' }]
}
test('lost telemetry hides previous healthy readings', () => {
  const rows = healthRows(snapshot, false)
  assert.equal(rows.length, 1)
  assert.equal(rows[0][1], 'Unavailable')
})
test('a connected chain does not imply a successful write', () => {
  const rows = healthRows(snapshot, true)
  assert.match(rows.find(([name]) => name === 'Local registry')[2], /31337/)
  assert.match(rows.find(([name]) => name === 'Checkpoint mirroring')[2], /Unconfirmed/)
})
test('training, inference and recovery have independent states', () => {
  const states = Object.fromEntries(healthRows({ ...snapshot, checkpoint_recovery_errors: 1 }, true))
  assert.equal(states['Synthetic auto-training'], 'Running')
  assert.equal(states['Image inference'], 'Loaded')
  assert.equal(states['Research image intake'], '3 pending review')
  assert.equal(states['Dataset readiness & integrity'], 'Not ready')
  assert.equal(states['Checkpoint recovery'], 'Review errors')
})
