import test from 'node:test'
import assert from 'node:assert/strict'
import { createLatestRequest, predictionPresentation, requestJson, errorMessage, imageRequestContext, isStalePrediction, setClientSession, onSessionExpired, roleCapabilities } from '../src/api.js'

test('a late response cannot overwrite a newer selected sample', async () => {
  const requests = createLatestRequest()
  let finishFirst
  const first = requests.run(() => new Promise(resolve => { finishFirst = resolve }))
  const second = await requests.run(async () => 'sample B')
  finishFirst('sample A')
  assert.deepEqual(second, { data: 'sample B' })
  assert.equal(await first, null)
})

test('changing inputs invalidates an in-flight result even if fetch ignores abort', async () => {
  const requests = createLatestRequest()
  let finish
  const pending = requests.run(() => new Promise(resolve => { finish = resolve }))
  requests.cancel()
  finish('previous image')
  assert.equal(await pending, null)
})

test('a superseded error cannot clear the current request state', async () => {
  const requests = createLatestRequest()
  let fail
  const first = requests.run(() => new Promise((resolve, reject) => { fail = reject }))
  const second = await requests.run(async () => 'new result')
  fail(new Error('old failure'))
  assert.equal(await first, null)
  assert.deepEqual(second, { data: 'new result' })
})

test('abstention never displays a score or positive/negative styling', () => {
  const abstention = predictionPresentation({ prediction_status: 'abstained', is_positive: null, synthetic_class_probability_percent: null })
  assert.equal(abstention.available, false)
  assert.equal(abstention.score, null)
  assert.equal(abstention.tone, 'var(--text-secondary)')
  assert.equal(predictionPresentation({ prediction_status: 'simulation_only', is_positive: true, synthetic_class_probability_percent: 78 }).positive, true)
})

test('research image scores remain explicitly uncalibrated and never render a diagnosis', () => {
  const input = { prediction_status: 'research_image_model', clinical_use: false, calibrated: false,
    research_model_probability_percent: 76.2, is_positive: true, prediction: 'MALIGNANT' }
  const view = predictionPresentation(input)
  assert.equal(view.score, 76.2)
  assert.equal(view.kind, 'research_image')
  assert.equal(view.heading, 'RESEARCH IMAGE CLASS 1')
  assert.doesNotMatch(view.heading, /MALIGNANT|diagnosis/i)
  assert.equal(predictionPresentation({ ...input, clinical_use: true }).available, false)
})

test('image disease is compatible with its own modality and independent of preset filters', () => {
  assert.deepEqual(imageRequestContext('pulmonary', 'pneumonia'), { modality: 'pulmonary', disease: 'pneumonia' })
  assert.throws(() => imageRequestContext('pulmonary', 'breast_cancer'), /matches/)
})

test('daemon model advancement hides synthetic results but preserves fixed image model reports', () => {
  const result = { prediction_status: 'simulation_only', model_round: 4, model_state_hash: 'earlier' }
  assert.equal(isStalePrediction(result, { model_round: 5, model_state_hash: 'newer' }), true)
  assert.equal(isStalePrediction(result, { model_round: 4, model_state_hash: 'earlier' }), false)
  assert.equal(isStalePrediction(result, { model_round: 3, model_state_hash: 'old-telemetry' }), false)
  assert.equal(isStalePrediction({ ...result, prediction_status: 'research_image_model' }, { model_round: 5 }), false)
})

test('HTTP validation errors retain their useful message', async () => {
  const originalFetch = globalThis.fetch
  globalThis.fetch = async () => ({ ok: false, status: 400, json: async () => ({ detail: [{ msg: 'Invalid modality' }] }) })
  try { await assert.rejects(requestJson('/test'), /Invalid modality/) } finally { globalThis.fetch = originalFetch }
  assert.equal(errorMessage({ secret: 'value' }, 'Invalid request'), 'Invalid request')
})

test('requests time out and abort without retrying mutations', async () => {
  const originalFetch = globalThis.fetch
  let calls = 0
  globalThis.fetch = (path, { signal }) => {
    calls++
    return new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))))
  }
  try { await assert.rejects(requestJson('/test', { method: 'POST', timeoutMs: 5 }), /timed out/) } finally { globalThis.fetch = originalFetch }
  assert.equal(calls, 1)
})

test('authenticated mutations send in-memory CSRF and same-origin cookies', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async (url, options) => { calls.push(options); return { ok: true, json: async () => ({ success: true }) } }
  setClientSession({ authenticated: true, csrf_token: 'session-csrf' })
  try {
    await requestJson('/api/annotations', { method: 'POST', headers: { 'Content-Type': 'application/json' } })
    await requestJson('/api/annotations')
    assert.equal(calls[0].credentials, 'same-origin')
    assert.equal(calls[0].headers.get('X-CSRF-Token'), 'session-csrf')
    assert.equal(calls[0].headers.get('Content-Type'), 'application/json')
    assert.equal(calls[1].headers.has('X-CSRF-Token'), false)
  } finally { globalThis.fetch = originalFetch; setClientSession(null) }
})

test('401 clears authentication once and cancels other active requests', async () => {
  const originalFetch = globalThis.fetch
  let expired = 0
  const unsubscribe = onSessionExpired(() => expired++)
  setClientSession({ authenticated: true, csrf_token: 'old-token' })
  let pendingSignal
  globalThis.fetch = async (url, options) => {
    if (url === '/pending') {
      pendingSignal = options.signal
      return new Promise((resolve, reject) => options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))))
    }
    return { ok: false, status: 401, json: async () => ({ detail: 'Authentication required' }) }
  }
  try {
    const pending = requestJson('/pending').catch(error => error)
    await assert.rejects(requestJson('/expired'), error => error.status === 401)
    assert.equal(expired, 1)
    assert.equal(pendingSignal.aborted, true)
    assert.equal((await pending).name, 'AbortError')
  } finally { globalThis.fetch = originalFetch; unsubscribe(); setClientSession(null) }
})

test('an obsolete 401 cannot expire a newly signed-in session', async () => {
  const originalFetch = globalThis.fetch
  let finish, expired = 0, latestToken
  const unsubscribe = onSessionExpired(() => expired++)
  setClientSession({ authenticated: true, csrf_token: 'old-session' })
  globalThis.fetch = (url, options) => url === '/old' ? new Promise(resolve => { finish = resolve }) :
    Promise.resolve({ ok: true, json: async () => { latestToken = options.headers.get('X-CSRF-Token'); return {} } })
  try {
    const old = requestJson('/old')
    setClientSession({ authenticated: true, csrf_token: 'new-session' })
    finish({ ok: false, status: 401, json: async () => ({ detail: 'Old session revoked' }) })
    await assert.rejects(old, error => error.status === 401)
    await requestJson('/new', { method: 'POST' })
    assert.equal(expired, 0)
    assert.equal(latestToken, 'new-session')
  } finally { globalThis.fetch = originalFetch; unsubscribe(); setClientSession(null) }
})

test('bad public login and forbidden actions do not expire an active session', async () => {
  const originalFetch = globalThis.fetch
  let expired = 0
  const unsubscribe = onSessionExpired(() => expired++)
  setClientSession({ authenticated: true, csrf_token: 'active-session' })
  globalThis.fetch = async url => ({ ok: false, status: url === '/login' ? 401 : 403, json: async () => ({}) })
  try {
    await assert.rejects(requestJson('/login', { publicAuth: true }), error => error.status === 401)
    await assert.rejects(requestJson('/restricted'), /Your role does not permit/)
    assert.equal(expired, 0)
  } finally { globalThis.fetch = originalFetch; unsubscribe(); setClientSession(null) }
})

test('role capabilities separate read, draft, review and administration', () => {
  const session = role => ({ authenticated: true, user: { role } })
  assert.deepEqual(roleCapabilities(session('viewer')), { predict: false, simulate: false, administer: false, annotate: false, intake: false, review: false, export: false })
  assert.equal(roleCapabilities(session('researcher')).simulate, true)
  assert.equal(roleCapabilities(session('researcher')).intake, true)
  assert.equal(roleCapabilities(session('researcher')).review, false)
  assert.equal(roleCapabilities(session('reviewer')).review, true)
  assert.equal(roleCapabilities(session('reviewer')).intake, true)
  assert.equal(roleCapabilities(session('reviewer')).simulate, false)
  assert.equal(roleCapabilities(session('admin')).administer, true)
  assert.equal(roleCapabilities({ authenticated: false, user: { role: 'admin' } }).administer, false)
})
