import { useEffect, useState } from 'react'
import { createLatestRequest, jsonPost, requestJson } from '../api'

export default function IntegrationsPanel({ session, prediction }) {
  const [requests] = useState(createLatestRequest)
  const [fhir, setFhir] = useState(null)
  const [chain, setChain] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [reportID, setReportID] = useState('')
  const [report, setReport] = useState(null)
  const [subject, setSubject] = useState('')
  const [busy, setBusy] = useState(false)
  const role = session.user.role
  const readReports = ['admin', 'reviewer'].includes(role)
  const score = prediction?.prediction_status === 'simulation_only' ? prediction.synthetic_class_probability_percent :
    prediction?.prediction_status === 'research_image_model' ? prediction.research_model_probability_percent : null
  const exportable = ['admin', 'reviewer', 'researcher'].includes(role) && typeof score === 'number' && Number.isFinite(score)
  const refresh = async () => {
    setLoading(true)
    setError(null)
    const result = await requests.run(signal => Promise.all([
      requestJson('/api/integrations/fhir/status', { signal }), requestJson('/api/blockchain/status', { signal })
    ]))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    setFhir(result.data[0])
    setChain(result.data[1])
  }
  useEffect(() => () => requests.cancel(), [requests])
  const read = async event => {
    event.preventDefault()
    setBusy(true)
    setReport(null)
    setError(null)
    try { setReport(await requestJson(`/api/integrations/fhir/diagnostic-reports/${encodeURIComponent(reportID)}`)) }
    catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  const download = async event => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const bundle = await requestJson('/api/integrations/fhir/research-export', jsonPost({
        subject_pseudonym: subject, model_id: prediction.model_state_hash || prediction.model_version,
        disease: prediction.disease, probability: score / 100, data_source: prediction.data_source, clinical_use: false
      }))
      const url = URL.createObjectURL(new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/fhir+json' }))
      const link = document.createElement('a')
      link.href = url
      link.download = 'BlockMed_Research_FHIR_Bundle.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  return <section className="section-card">
    <div className="section-header"><h2>Integration status</h2><button className="btn" onClick={refresh} disabled={loading}>{loading ? 'Checking…' : 'Check configured integrations'}</button></div>
    <div className="panel-body">
      <p className="helper-text">Check the explicitly configured services. Simulation centers are separate from hospital connections. These controls never submit patient records or blockchain transactions.</p>
      {error && <p role="alert" className="form-error">{error}</p>}
      <h3>FHIR R4 · read-only</h3>
      <p>{fhir ? fhir.connected ? `Connected · FHIR ${fhir.fhir_version}` : fhir.reason : 'Not checked'}</p>
      <p className="helper-text">A capability check confirms protocol access. It does not verify hospital affiliation or consent. Patient reports are fetched only when requested below.</p>
      {readReports && <form onSubmit={read}>
        <label className="form-field">FHIR DiagnosticReport ID<input required pattern="[A-Za-z0-9.-]{1,64}" maxLength={64} value={reportID} onChange={event => setReportID(event.target.value)} /></label>
        <button className="btn" disabled={busy || !fhir?.connected}>Read selected report</button>
      </form>}
      {report && <details><summary>Selected report resource</summary><pre className="metadata-json">{JSON.stringify(report, null, 2)}</pre></details>}
      <h3>Local blockchain · development only</h3>
      {chain?.local_audit_mirror && <p>Audit mirror enabled · local development accounts submit synthetic scores. Registry decisions do not control training.</p>}
      <p>{chain ? chain.connected ? `Verified local EVM · chain ${chain.chain_id} · round ${chain.current_round}` : chain.reason : 'Not checked'}</p>
      <p className="helper-text">No real funds or hospital identities are verified. Hash anchoring and asserted validator metrics cannot establish clinical model validity. The application has no signing keys.</p>
      <h3>Offline research export</h3>
      <p className="helper-text">Download the current model result as a preliminary FHIR research bundle. This does not write to a hospital system or declare a clinical diagnosis.</p>
      {exportable ? <form onSubmit={download}>
        <label className="form-field">Research subject pseudonym<input required pattern="[A-Za-z0-9._-]{1,64}" maxLength={64} value={subject} onChange={event => setSubject(event.target.value)} /></label>
        <button className="btn" disabled={busy}>Download research FHIR bundle</button>
      </form> : <p className="helper-text">Run an authorized model request to export its research result.</p>}
    </div>
  </section>
}
