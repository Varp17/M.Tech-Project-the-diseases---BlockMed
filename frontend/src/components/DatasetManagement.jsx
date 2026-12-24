import { useCallback, useEffect, useState } from 'react'
import { ShieldCheck, Eye, Layers, AlertTriangle, CheckCircle2, XCircle } from 'lucide-react'
import { createLatestRequest, jsonPost, requestJson } from '../api'

const VIEWS = [
  ['queue', 'Review Queue'],
  ['inspector', 'Image Inspector'],
  ['approved', 'Approved Dataset'],
  ['rejected', 'Rejected Records'],
  ['versions', 'Dataset Versions'],
  ['quality', 'Data Quality'],
  ['audit', 'Audit History'],
]

export default function DatasetManagement({ capabilities, onDataChanged }) {
  const [view, setView] = useState('queue')
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [search, setSearch] = useState('')
  const [diseaseFilter, setDiseaseFilter] = useState('all')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const [selected, setSelected] = useState(null)
  const [labelDefs, setLabelDefs] = useState({})
  const [reviewStatus, setReviewStatus] = useState('approved')
  const [refLabel, setRefLabel] = useState('0')
  const [refStandard, setRefStandard] = useState('radiologist_consensus')
  const [comment, setComment] = useState('')
  const [rejectionReason, setRejectionReason] = useState('')
  const [withdrawReason, setWithdrawReason] = useState('')
  const [authSource, setAuthSource] = useState('public_benchmark_license')
  const [authEvidence, setAuthEvidence] = useState('')
  const [busy, setBusy] = useState(false)

  const [snapshots, setSnapshots] = useState([])
  const [snapVersion, setSnapVersion] = useState('')
  const [snapDisease, setSnapDisease] = useState('pneumonia')
  const [snapModality, setSnapModality] = useState('pulmonary')
  const [snapDesc, setSnapDesc] = useState('')
  const [compareBase, setCompareBase] = useState('')
  const [compareTarget, setCompareTarget] = useState('')
  const [compareResult, setCompareResult] = useState(null)
  const [verifyResult, setVerifyResult] = useState(null)

  const [quality, setQuality] = useState(null)
  const [history, setHistory] = useState([])
  const [requests] = useState(createLatestRequest)

  const loadList = useCallback(async () => {
    setLoading(true)
    setError(null)
    const params = new URLSearchParams({ limit: '20', offset: String(offset) })
    if (diseaseFilter !== 'all') params.set('disease', diseaseFilter)
    if (view === 'approved') params.set('review_status', 'approved')
    const result = await requests.run(signal => Promise.all([
      requestJson(`/api/intake/images?${params.toString()}`, { signal }),
      requestJson('/api/governance/label-definitions', { signal }),
    ]))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    setItems(result.data[0].items || [])
    setTotal(result.data[0].total || 0)
    setLabelDefs(result.data[1].definitions || {})
  }, [offset, diseaseFilter, view, requests])

  const loadGovernancePanels = useCallback(async () => {
    try {
      if (view === 'versions') {
        const res = await requestJson('/api/governance/snapshots')
        setSnapshots(res.items || [])
      } else if (view === 'quality') {
        setQuality(await requestJson('/api/governance/quality'))
      } else if (view === 'audit') {
        const res = await requestJson('/api/governance/history?limit=100')
        setHistory(res.items || [])
      }
    } catch (failure) {
      setError(failure.message)
    }
  }, [view])

  useEffect(() => {
    const t = setTimeout(() => { loadList(); loadGovernancePanels() }, 0)
    return () => { clearTimeout(t); requests.cancel() }
  }, [loadList, loadGovernancePanels, requests])

  const openInspector = item => {
    setSelected(item)
    setReviewStatus(item.review_status === 'pending_review' ? 'approved' : item.review_status)
    setRefLabel(item.reference_label !== null && item.reference_label !== undefined ? String(item.reference_label) : '0')
    setRefStandard(item.reference_standard && item.reference_standard !== 'unverified' ? item.reference_standard : 'radiologist_consensus')
    setComment(item.review_comment || '')
    setRejectionReason(item.rejection_reason || '')
    setWithdrawReason('')
    setNotice(null)
    setError(null)
    setView('inspector')
  }

  const submitReview = async event => {
    event.preventDefault()
    if (!selected || busy) return
    if (reviewStatus === 'rejected' && !window.confirm('Confirm rejecting this image from training?')) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await requestJson(`/api/governance/reviews/${encodeURIComponent(selected.id)}`, jsonPost({
        revision: selected.revision || 1,
        review_status: reviewStatus,
        reference_label: reviewStatus === 'approved' || refLabel !== '' ? Number(refLabel) : null,
        reference_standard: refStandard,
        comment,
        rejection_reason: rejectionReason,
      }))
      setSelected(updated)
      setNotice(`Saved review status '${updated.review_status}' (revision ${updated.revision}).`)
      await loadList()
      if (onDataChanged) onDataChanged()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const handleAuthorize = async () => {
    if (!selected || busy) return
    if (authEvidence.trim().length < 3) {
      setError('Enter authorization evidence (at least 3 characters).')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await requestJson(`/api/governance/authorization/${encodeURIComponent(selected.id)}/authorize`, jsonPost({
        revision: selected.revision || 1,
        source: authSource.trim(),
        evidence: authEvidence.trim(),
      }))
      setSelected(updated)
      setAuthEvidence('')
      setNotice(`Research authorization granted (revision ${updated.revision}).`)
      await loadList()
      if (onDataChanged) onDataChanged()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const handleWithdraw = async () => {
    if (!selected || busy) return
    if (withdrawReason.trim().length < 3) {
      setError('Enter a withdrawal reason (at least 3 characters).')
      return
    }
    if (!window.confirm('Withdraw this contribution? It will be excluded from future training and any affected snapshots will be invalidated.')) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await requestJson(`/api/governance/withdraw/${encodeURIComponent(selected.id)}`, jsonPost({
        revision: selected.revision || 1,
        withdrawal_reason: withdrawReason.trim(),
      }))
      setSelected(res.record)
      setNotice(`Contribution withdrawn. Affected snapshots invalidated: ${res.affected_snapshot_ids.length}.`)
      await loadList()
      if (onDataChanged) onDataChanged()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCreateSnapshot = async event => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await requestJson('/api/governance/snapshots', jsonPost({
        version: snapVersion.trim(),
        disease: snapDisease,
        modality: snapModality,
        description: snapDesc.trim(),
      }))
      setNotice(`Created immutable snapshot ${created.version} (${created.total_records} records).`)
      setSnapVersion('')
      setSnapDesc('')
      await loadGovernancePanels()
      if (onDataChanged) onDataChanged()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCompare = async () => {
    if (!compareBase || !compareTarget) return
    setError(null)
    try {
      setCompareResult(await requestJson(`/api/governance/snapshots/compare?base_id=${encodeURIComponent(compareBase)}&target_id=${encodeURIComponent(compareTarget)}`))
    } catch (failure) {
      setError(failure.message)
    }
  }

  const handleVerifySnapshot = async id => {
    setError(null)
    try {
      setVerifyResult(await requestJson(`/api/governance/snapshots/${encodeURIComponent(id)}/verify`))
    } catch (failure) {
      setError(failure.message)
    }
  }

  const q = search.toLowerCase().trim()
  const filtered = items.filter(item => {
    const matchesSearch = !q || [item.sample_id, item.patient_id, item.hospital_id, item.disease, item.image_sha256]
      .some(v => String(v || '').toLowerCase().includes(q))
    if (!matchesSearch) return false
    if (view === 'queue') return ['pending_review', 'under_review', 'revision_required'].includes(item.review_status)
    if (view === 'approved') return item.review_status === 'approved'
    if (view === 'rejected') return ['rejected', 'withdrawn'].includes(item.review_status)
    return true
  })

  const currentLabels = selected ? labelDefs[selected.disease]?.labels : null

  return (
    <section className="section-card" aria-label="Dataset management and governance">
      <div className="section-header">
        <div className="section-title">
          <ShieldCheck size={18} color="var(--google-blue)" />
          <span>Dataset management</span>
        </div>
        <button className="btn" onClick={() => { loadList(); loadGovernancePanels() }} disabled={loading}>
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      <div className="panel-body">
        <div className="preset-chips" role="tablist" aria-label="Dataset management views">
          {VIEWS.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={view === key}
              className={`preset-chip ${view === key ? 'active' : ''}`}
              onClick={() => { setView(key); setError(null) }}>
              {label}
            </button>
          ))}
        </div>

        {error && <p role="alert" className="form-error">{error}</p>}
        {notice && <p role="status" className="save-notice">{notice}</p>}

        {(view === 'queue' || view === 'approved' || view === 'rejected') && <>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <input className="attack-select" style={{ flex: '1 1 220px' }} placeholder="Search sample, patient, site, or SHA-256…"
              value={search} onChange={e => setSearch(e.target.value)} aria-label="Search dataset records" />
            <select className="attack-select" value={diseaseFilter} onChange={e => { setOffset(0); setDiseaseFilter(e.target.value) }} aria-label="Filter by disease">
              <option value="all">All diseases</option>
              <option value="breast_cancer">Breast cancer</option>
              <option value="tuberculosis">Tuberculosis</option>
              <option value="pneumonia">Pneumonia</option>
              <option value="melanoma">Melanoma</option>
            </select>
          </div>

          <div className="table-scroll">
            <table className="google-table">
              <thead>
                <tr>
                  <th>Sample</th><th>Disease & Split</th><th>Patient / Site</th><th>Status</th><th>Training</th><th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(item => (
                  <tr key={item.id}>
                    <td><strong>{item.sample_id}</strong><br /><small className="font-mono">{String(item.image_sha256 || '—').slice(0, 12)}…</small></td>
                    <td>{item.disease} · {item.split}<br /><small>{item.source}</small></td>
                    <td>{item.patient_id}<br /><small>{item.hospital_id}</small></td>
                    <td>
                      <strong>{item.review_status}</strong>
                      {(item.rejection_reason || item.withdrawal_reason) && <><br /><small>{item.rejection_reason || item.withdrawal_reason}</small></>}
                    </td>
                    <td>{item.training_eligible ? <CheckCircle2 size={15} color="var(--google-green)" /> : <XCircle size={15} color="var(--text-tertiary)" />} {item.training_eligible ? 'Eligible' : 'Excluded'}</td>
                    <td><button type="button" className="btn" onClick={() => openInspector(item)}><Eye size={14} /> Inspect</button></td>
                  </tr>
                ))}
                {!filtered.length && <tr><td colSpan={6}>{loading ? 'Loading records…' : 'No matching records in this view.'}</td></tr>}
              </tbody>
            </table>
          </div>

          {total > 20 && (
            <div className="pagination">
              <button className="btn" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous</button>
              <span>Showing {offset + 1}–{Math.min(total, offset + items.length)} of {total}</span>
              <button className="btn" disabled={offset + 20 >= total} onClick={() => setOffset(offset + 20)}>Next</button>
            </div>
          )}
        </>}

        {view === 'inspector' && (
          selected ? (
            <div className="annotation-form">
              <h3>Inspect & Review · {selected.sample_id} (rev {selected.revision || 1})</h3>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '18px', marginBottom: '16px' }}>
                <img className="upload-preview" src={`/api/intake/images/${encodeURIComponent(selected.id)}/image`} alt={selected.sample_id} />
                <div style={{ flex: '1 1 300px', fontSize: '0.82rem' }}>
                  <p><strong>Disease:</strong> {selected.disease} · <strong>Split:</strong> {selected.split} · <strong>Status:</strong> {selected.review_status}</p>
                  <p><strong>Patient:</strong> {selected.patient_id} · <strong>Site:</strong> {selected.hospital_id} · <strong>Submitted by:</strong> {selected.submitted_by?.username}</p>
                  <p><strong>Research authorization:</strong> {selected.research_authorization?.status || 'pending'} {selected.research_authorization?.authorized_by?.username ? `by ${selected.research_authorization.authorized_by.username}` : ''}</p>
                  <p><strong>Training eligible:</strong> {selected.training_eligible ? 'Yes' : 'No'} {selected.eligibility_reasons?.length ? `(${selected.eligibility_reasons.join('; ')})` : ''}</p>
                  <details><summary>Full provenance</summary><pre className="metadata-json">{JSON.stringify(selected.provenance, null, 2)}</pre></details>
                </div>
              </div>

              {capabilities.review ? (
                <form onSubmit={submitReview}>
                  <div className="form-grid">
                    <label className="form-field">Review decision
                      <select value={reviewStatus} onChange={e => setReviewStatus(e.target.value)}>
                        <option value="under_review">Under review</option>
                        <option value="approved">Approved</option>
                        <option value="revision_required">Revision required</option>
                        <option value="rejected">Rejected</option>
                      </select>
                    </label>
                    <label className="form-field">Human reference label
                      <select value={refLabel} onChange={e => setRefLabel(e.target.value)}>
                        <option value="0">0 — {currentLabels?.['0'] || 'Target absent'}</option>
                        <option value="1">1 — {currentLabels?.['1'] || 'Target present'}</option>
                      </select>
                    </label>
                    <label className="form-field">Reference standard
                      <select value={refStandard} onChange={e => setRefStandard(e.target.value)}>
                        <option value="radiologist_consensus">Radiologist consensus</option>
                        <option value="pathology">Pathology confirmation</option>
                        <option value="dataset_label">Public dataset label</option>
                        <option value="unverified">Unverified</option>
                      </select>
                    </label>
                  </div>
                  <label className="form-field">Reviewer comment<textarea rows={2} value={comment} onChange={e => setComment(e.target.value)} /></label>
                  {(reviewStatus === 'rejected' || reviewStatus === 'revision_required') && (
                    <label className="form-field">Rejection / revision reason<input required value={rejectionReason} onChange={e => setRejectionReason(e.target.value)} /></label>
                  )}
                  <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save review decision'}</button>
                </form>
              ) : (
                <p className="permission-note">Reviewer or administrator role required to approve or reject records.</p>
              )}

              {capabilities.review && selected.review_status !== 'withdrawn' && selected.research_authorization?.status !== 'authorized' && (
                <div style={{ marginTop: '14px', paddingTop: '12px', borderTop: '1px solid var(--border-light)' }}>
                  <h4>Confirm research-use authorization</h4>
                  <div className="form-grid">
                    <label className="form-field">Authorization source
                      <input value={authSource} onChange={e => setAuthSource(e.target.value)} placeholder="e.g. public_benchmark_license" />
                    </label>
                    <label className="form-field">Authorization evidence
                      <input value={authEvidence} onChange={e => setAuthEvidence(e.target.value)} placeholder="e.g. CC BY 4.0 PneumoniaMNIST protocol" />
                    </label>
                  </div>
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={handleAuthorize}>Authorize research use</button>
                </div>
              )}

              {capabilities.intake && selected.review_status !== 'withdrawn' && (
                <div style={{ marginTop: '16px', paddingTop: '12px', borderTop: '1px solid var(--border-light)' }}>
                  <label className="form-field">Withdraw contribution (reason)<input placeholder="Reason for withdrawal…" value={withdrawReason} onChange={e => setWithdrawReason(e.target.value)} /></label>
                  <button type="button" className="btn" disabled={busy} onClick={handleWithdraw}>Withdraw from dataset</button>
                </div>
              )}
            </div>
          ) : (
            <p className="empty-state">Select a record from Review Queue, Approved Dataset, or Rejected Records to inspect it.</p>
          )
        )}

        {view === 'versions' && <>
          {capabilities.review && (
            <form onSubmit={handleCreateSnapshot} className="annotation-form">
              <h3><Layers size={16} /> Create immutable dataset snapshot</h3>
              <div className="form-grid">
                <label className="form-field">Version<input required placeholder="e.g. v1.0" value={snapVersion} onChange={e => setSnapVersion(e.target.value)} /></label>
                <label className="form-field">Disease
                  <select value={snapDisease} onChange={e => {
                    const d = e.target.value
                    setSnapDisease(d)
                    setSnapModality(d === 'breast_cancer' ? 'oncology' : d === 'melanoma' ? 'dermatology' : 'pulmonary')
                  }}>
                    <option value="pneumonia">Pneumonia</option>
                    <option value="tuberculosis">Tuberculosis</option>
                    <option value="breast_cancer">Breast cancer</option>
                    <option value="melanoma">Melanoma</option>
                  </select>
                </label>
                <label className="form-field">Description<input placeholder="Optional notes" value={snapDesc} onChange={e => setSnapDesc(e.target.value)} /></label>
              </div>
              <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create snapshot'}</button>
            </form>
          )}

          <div className="table-scroll">
            <table className="google-table">
              <thead><tr><th>Version</th><th>Disease</th><th>Counts (T/V/Te)</th><th>Status</th><th>Manifest SHA-256</th><th>Actions</th></tr></thead>
              <tbody>
                {snapshots.map(s => (
                  <tr key={s.id}>
                    <td><strong>{s.version}</strong></td>
                    <td>{s.disease}</td>
                    <td>{s.train_count} / {s.validation_count} / {s.test_count} (total {s.total_records})</td>
                    <td>{s.invalidated ? `Invalidated (${s.invalidation_reason})` : 'Valid'}</td>
                    <td className="font-mono">{s.manifest_sha256.slice(0, 14)}…</td>
                    <td><button type="button" className="btn" onClick={() => handleVerifySnapshot(s.id)}>Verify</button></td>
                  </tr>
                ))}
                {!snapshots.length && <tr><td colSpan={6}>No dataset snapshots created yet.</td></tr>}
              </tbody>
            </table>
          </div>

          {snapshots.length >= 2 && (
            <div className="annotation-form" style={{ marginTop: '14px' }}>
              <h4>Compare snapshots</h4>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <select className="attack-select" value={compareBase} onChange={e => setCompareBase(e.target.value)}>
                  <option value="">Base version…</option>
                  {snapshots.map(s => <option key={s.id} value={s.id}>{s.version}</option>)}
                </select>
                <select className="attack-select" value={compareTarget} onChange={e => setCompareTarget(e.target.value)}>
                  <option value="">Target version…</option>
                  {snapshots.map(s => <option key={s.id} value={s.id}>{s.version}</option>)}
                </select>
                <button type="button" className="btn" onClick={handleCompare}>Compare</button>
              </div>
              {compareResult && <pre className="metadata-json">{JSON.stringify(compareResult, null, 2)}</pre>}
            </div>
          )}

          {verifyResult && <pre className="metadata-json">{JSON.stringify(verifyResult, null, 2)}</pre>}
        </>}

        {view === 'quality' && quality && (
          <div>
            <p className="helper-text">Total records: {quality.total_records} · Integrity failures: {quality.integrity_failure_count} · Leakage warnings: {quality.leakage_warnings.length}</p>
            {quality.integrity_failures.map((f, idx) => (
              <p key={idx} className="form-error"><AlertTriangle size={14} /> {f.intake_id}: {f.issue}</p>
            ))}
            {quality.leakage_warnings.map((w, idx) => (
              <p key={idx} className="form-error"><AlertTriangle size={14} /> {w.intake_id}: {w.issue}</p>
            ))}
            {quality.model_lineage_flags.length > 0 && (
              <details open><summary>Model lineage withdrawal flags ({quality.model_lineage_flags.length})</summary>
                <pre className="metadata-json">{JSON.stringify(quality.model_lineage_flags, null, 2)}</pre>
              </details>
            )}
            {!quality.integrity_failures.length && !quality.leakage_warnings.length && !quality.model_lineage_flags.length && (
              <p className="save-notice">No integrity failures, leakage warnings, or withdrawal flags detected.</p>
            )}
          </div>
        )}

        {view === 'audit' && (
          <div className="table-scroll">
            <table className="google-table">
              <thead><tr><th>Timestamp</th><th>Intake ID</th><th>Transition</th><th>Actor</th><th>Notes</th></tr></thead>
              <tbody>
                {history.map(h => (
                  <tr key={h.event_id}>
                    <td>{h.timestamp}</td>
                    <td className="font-mono">{h.intake_id.slice(0, 12)}…</td>
                    <td>{h.from_status || '—'} → <strong>{h.to_status}</strong> (rev {h.revision})</td>
                    <td>{h.actor?.username} ({h.actor?.role})</td>
                    <td>{h.rejection_reason || h.withdrawal_reason || h.comment || '—'}</td>
                  </tr>
                ))}
                {!history.length && <tr><td colSpan={5}>No review audit events recorded yet.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}
