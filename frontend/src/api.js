export function errorMessage(detail, fallback = 'Request failed') {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(item => item.msg || 'Invalid input').join('; ')
  return fallback
}

let csrfToken = null
let sessionGeneration = 0
const sessionExpiryListeners = new Set()
const activeRequests = new Set()

// Session secrets live in memory; no credentials are persisted in web storage.
export function setClientSession(session) {
  sessionGeneration++
  csrfToken = session?.authenticated ? session.csrf_token || null : null
  activeRequests.forEach(controller => controller.abort())
  activeRequests.clear()
}

export function onSessionExpired(listener) {
  sessionExpiryListeners.add(listener)
  return () => sessionExpiryListeners.delete(listener)
}

export function roleCapabilities(session) {
  const role = session?.user?.role
  const admin = session?.authenticated === true && role === 'admin'
  const reviewer = session?.authenticated === true && role === 'reviewer'
  const researcher = session?.authenticated === true && role === 'researcher'
  return {
    predict: admin || reviewer || researcher,
    simulate: admin || researcher,
    administer: admin,
    annotate: admin || reviewer || researcher,
    intake: admin || reviewer || researcher,
    review: admin || reviewer,
    export: admin
  }
}

// POST requests are never retried automatically: a timeout may follow a committed change.
export async function requestJson(path, { timeoutMs = 15000, signal, publicAuth = false, ...options } = {}) {
  const controller = new AbortController()
  activeRequests.add(controller)
  const requestSession = sessionGeneration
  const headers = new Headers(options.headers)
  const method = (options.method || 'GET').toUpperCase()
  if (!publicAuth && csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-CSRF-Token', csrfToken)
  let timedOut = false
  const abort = () => controller.abort()
  if (signal?.aborted) controller.abort()
  signal?.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(() => { timedOut = true; controller.abort() }, timeoutMs)
  try {
    const response = await fetch(path, { ...options, headers, credentials: 'same-origin', signal: controller.signal })
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      if (response.status === 401 && !publicAuth && requestSession === sessionGeneration) {
        setClientSession(null)
        sessionExpiryListeners.forEach(listener => listener())
      }
      const error = new Error(errorMessage(data?.detail, response.status === 403 ? 'Your role does not permit this action.' : `Request failed (${response.status})`))
      error.status = response.status
      throw error
    }
    if (data === null) throw new Error('The server returned an invalid response')
    return data
  } catch (error) {
    if (timedOut) throw new Error('The request timed out. Refresh the current state before trying again.')
    if (error.name === 'TypeError') throw new Error('Unable to reach the server. Check the connection and retry.')
    throw error
  } finally {
    activeRequests.delete(controller)
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

// Cancellation alone is insufficient: a response may already have completed.
// A generation check also discards late responses from superseded inputs.
export function createLatestRequest() {
  let generation = 0
  let active = null
  const cancel = () => { generation++; active?.abort(); active = null }
  return {
    cancel,
    async run(task) {
      cancel()
      const current = generation
      const controller = new AbortController()
      active = controller
      try {
        const data = await task(controller.signal)
        return current === generation ? { data } : null
      } catch (error) {
        return current === generation ? { error } : null
      } finally {
        if (current === generation) active = null
      }
    }
  }
}

export const jsonPost = payload => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(payload)
})

export const IMAGE_DISEASES = {
  oncology: ['breast_cancer'], pulmonary: ['tuberculosis', 'pneumonia'], dermatology: ['melanoma']
}

export function imageRequestContext(modality, disease) {
  if (!IMAGE_DISEASES[modality]?.includes(disease)) throw new Error('Choose a disease that matches the selected image modality.')
  return { modality, disease }
}

export function isStalePrediction(prediction, status) {
  if (prediction?.prediction_status !== 'simulation_only' || !status) return false
  const resultRound = prediction.model_round
  const statusRound = status.model_round
  if (typeof resultRound !== 'number' || typeof statusRound !== 'number') return false
  if (statusRound > resultRound) return true
  return statusRound === resultRound && Boolean(prediction.model_state_hash && status.model_state_hash && prediction.model_state_hash !== status.model_state_hash)
}

export function predictionPresentation(prediction) {
  const researchImage = prediction.prediction_status === 'research_image_model' && prediction.clinical_use === false && prediction.calibrated === false
  const synthetic = prediction.prediction_status === 'simulation_only'
  const score = researchImage ? prediction.research_model_probability_percent : prediction.synthetic_class_probability_percent
  const available = (researchImage || synthetic) && typeof prediction.is_positive === 'boolean' && typeof score === 'number' && Number.isFinite(score)
  return {
    available,
    kind: available ? (researchImage ? 'research_image' : 'synthetic') : 'unavailable',
    heading: available ? `${researchImage ? 'RESEARCH IMAGE' : 'SYNTHETIC'} CLASS ${prediction.is_positive ? 1 : 0}` : 'ANALYSIS UNAVAILABLE',
    scoreLabel: researchImage ? 'Research image class 1 score' : 'Synthetic class 1 score',
    positive: available && prediction.is_positive === true,
    score: available ? Math.max(0, Math.min(100, score)) : null,
    tone: available ? (prediction.is_positive ? 'var(--google-amber-text)' : 'var(--google-blue)') : 'var(--text-secondary)'
  }
}
