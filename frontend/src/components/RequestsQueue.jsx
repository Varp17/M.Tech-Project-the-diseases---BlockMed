import { useCallback, useEffect, useState } from 'react'
import { ClipboardCheck, RefreshCw } from 'lucide-react'
import { createLatestRequest, requestJson } from '../api'

const STATUS_BADGES = {
  pending_review: { label: 'Pending Review', bg: '#fef3c7', color: '#92400e', border: '#fde68a' },
  approved: { label: 'Approved', bg: '#ecfdf5', color: '#065f46', border: '#a7f3d0' },
  rejected: { label: 'Rejected', bg: '#fef2f2', color: '#991b1b', border: '#fecaca' },
  needs_revision: { label: 'Needs Revision', bg: '#eff6ff', color: '#1e40af', border: '#bfdbfe' },
}

export default function RequestsQueue({ onNavigateTab }) {
  const [items, setItems] = useState([])
  const [summary, setSummary] = useState(null)
  const [statusFilter, setStatusFilter] = useState('all')
  const [diseaseFilter, setDiseaseFilter] = useState('all')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [requests] = useState(createLatestRequest)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    const params = new URLSearchParams({ limit: '50', offset: '0' })
    if (statusFilter !== 'all') params.set('review_status', statusFilter)
    if (diseaseFilter !== 'all') params.set('disease', diseaseFilter)
    const result = await requests.run(signal => requestJson(`/api/intake/images?${params.toString()}`, { signal }))
    if (!result) return
    setLoading(false)
    if (result.error) {
      setError(result.error.message || 'Could not load request queue.')
      return
    }
    setItems(result.data.items || [])
    setSummary(result.data.summary || null)
  }, [statusFilter, diseaseFilter, requests])

  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => {
      clearTimeout(timer)
      requests.cancel()
    }
  }, [load, requests])

  const badge = status => {
    const style = STATUS_BADGES[status] || { label: status || 'Unknown', bg: '#f1f5f9', color: '#334155', border: '#cbd5e1' }
    return (
      <span style={{
        display: 'inline-block',
        padding: '0.2rem 0.55rem',
        borderRadius: '999px',
        fontSize: '0.74rem',
        fontWeight: 600,
        background: style.bg,
        color: style.color,
        border: `1px solid ${style.border}`,
      }}>
        {style.label}
      </span>
    )
  }

  return (
    <section className="section-card">
      <div className="section-header">
        <div className="section-title">
          <ClipboardCheck size={18} />
          <span>Requests &amp; Approvals Queue</span>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <button className="btn" onClick={load} disabled={loading}>
            <RefreshCw size={14} /> {loading ? 'Refreshing…' : 'Refresh'}
          </button>
          {onNavigateTab && (
            <button className="btn btn-primary" onClick={() => onNavigateTab('datasets')}>
              Open Dataset Library
            </button>
          )}
        </div>
      </div>

      <div className="panel-body">
        <p className="helper-text">
          Review submitted research images, check provenance, and track approval status before any data enters a training snapshot.
          Self-approval is blocked server-side.
        </p>

        {summary && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '0.75rem', marginBottom: '1rem' }}>
            <div style={{ padding: '0.75rem', borderRadius: '10px', border: '1px solid #e2e8f0', background: '#f8fafc' }}>
              <div style={{ fontSize: '0.72rem', color: '#64748b', fontWeight: 600 }}>TOTAL REQUESTS</div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: '#0f172a' }}>{summary.total ?? 0}</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '10px', border: '1px solid #fde68a', background: '#fffbeb' }}>
              <div style={{ fontSize: '0.72rem', color: '#92400e', fontWeight: 600 }}>PENDING REVIEW</div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: '#92400e' }}>{summary.pending_review ?? 0}</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '10px', border: '1px solid #a7f3d0', background: '#ecfdf5' }}>
              <div style={{ fontSize: '0.72rem', color: '#065f46', fontWeight: 600 }}>TRAINING ELIGIBLE</div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: '#065f46' }}>{summary.training_eligible ?? 0}</div>
            </div>
          </div>
        )}

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
          <label className="form-field" style={{ minWidth: '180px' }}>
            Status
            <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
              <option value="all">All statuses</option>
              <option value="pending_review">Pending Review</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
          </label>
          <label className="form-field" style={{ minWidth: '180px' }}>
            Disease
            <select value={diseaseFilter} onChange={e => setDiseaseFilter(e.target.value)}>
              <option value="all">All diseases</option>
              <option value="pneumonia">Pneumonia</option>
              <option value="melanoma">Skin Lesion / Melanoma</option>
              <option value="breast_cancer">Breast Cancer</option>
            </select>
          </label>
        </div>

        {error && <p className="form-error" role="alert">{error}</p>}

        <div className="table-scroll">
          <table className="google-table">
            <thead>
              <tr>
                <th>Request ID</th>
                <th>Hospital</th>
                <th>Disease</th>
                <th>Split</th>
                <th>Submitted By</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map(item => (
                <tr key={item.id}>
                  <td style={{ fontFamily: 'monospace', fontSize: '0.78rem' }}>{String(item.id).slice(0, 8)}…</td>
                  <td>{item.hospital_id || '—'}</td>
                  <td>{item.disease || '—'}</td>
                  <td>{item.split || '—'}</td>
                  <td>{typeof item.submitted_by === 'object' ? item.submitted_by?.username || '—' : item.submitted_by || '—'}</td>
                  <td>{badge(item.review_status)}</td>
                </tr>
              ))}
              {!items.length && (
                <tr>
                  <td colSpan={6}>
                    {loading ? 'Loading requests…' : 'No submitted requests match the current filter.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
