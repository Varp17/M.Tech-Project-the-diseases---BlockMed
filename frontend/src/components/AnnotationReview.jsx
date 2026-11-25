import { useCallback, useEffect, useState } from 'react'
import { ClipboardCheck, Download } from 'lucide-react'
import { createLatestRequest, jsonPost, requestJson } from '../api'

const diseaseOptions = [
  ['breast_cancer', 'Breast cancer'], ['tuberculosis', 'Tuberculosis'],
  ['pneumonia', 'Pneumonia'], ['melanoma', 'Melanoma']
]

function AnnotationForm({ context, record, onSaved, onCancel, canReview, session }) {
  const [form, setForm] = useState(() => record || {
    sample_id: context.sampleId, patient_id: context.synthetic ? `demo-${context.sampleId}` : '',
    hospital_id: context.synthetic ? 'demo' : '', disease: context.disease || '',
    source: context.synthetic ? 'synthetic' : 'user_image', split: 'train', reference_label: null,
    review_status: 'draft', reference_standard: context.synthetic ? 'simulation' : 'unverified',
    notes: '', image_sha256: context.imageHash || null
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const update = (key, value) => { setForm(previous => ({ ...previous, [key]: value })); setError(null) }
  const submit = async event => {
    event.preventDefault()
    if (saving) return
    if (!canReview && form.review_status !== 'draft') {
      setError('A reviewer or administrator is required to change reference-label review status.'); return
    }
    if (form.review_status === 'reviewed' && (form.reference_label === null || form.reference_standard === 'unverified')) {
      setError('A reviewed annotation requires a reference label and an established reference standard.'); return
    }
    setSaving(true)
    setError(null)
    try {
      const fields = ['sample_id', 'patient_id', 'hospital_id', 'disease', 'source', 'split', 'reference_label', 'review_status', 'reference_standard', 'notes', 'image_sha256']
      const payload = Object.fromEntries(fields.map(key => [key, form[key]]))
      if (record) payload.revision = record.revision
      await requestJson(record ? `/api/annotations/${record.id}` : '/api/annotations', {
        ...jsonPost(payload), method: record ? 'PUT' : 'POST'
      })
      onSaved()
    } catch (failure) { setError(failure.message) }
    finally { setSaving(false) }
  }
  return <form onSubmit={submit} className="annotation-form">
    <h3>{record ? `Edit annotation #${record.id}` : 'Create annotation'}</h3>
    <p className="helper-text">Source: {form.source} · Sample: {form.sample_id}{record && ` · Revision: ${record.revision}`}. Use pseudonymous identifiers; do not enter patient names.</p>
    <p className="helper-text">{session.auth_enabled ? `Changes are attributed to ${session.user.username} (${session.user.role}) by the server.` : 'Development mode: reviewer identity is not authenticated.'}{record?.reviewed_by?.username && ` Reviewed by ${record.reviewed_by.username}.`}</p>
    <fieldset disabled={saving}>
      <div className="form-grid">
        <label className="form-field">Patient pseudonym<input required maxLength={120} value={form.patient_id} onChange={event => update('patient_id', event.target.value)} /></label>
        <label className="form-field">Hospital / site pseudonym<input required maxLength={64} value={form.hospital_id} onChange={event => update('hospital_id', event.target.value)} /></label>
        <label className="form-field">Disease group<select required value={form.disease} onChange={event => update('disease', event.target.value)}><option value="" disabled>Choose the reference target</option>{diseaseOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="form-field">Dataset split<select value={form.split} onChange={event => update('split', event.target.value)}><option value="train">Training</option><option value="validation">Validation</option><option value="test">Held-out test</option></select></label>
        <label className="form-field">Reference label<select value={form.reference_label ?? ''} onChange={event => update('reference_label', event.target.value === '' ? null : Number(event.target.value))}><option value="">Unlabelled</option><option value="0">Class 0 / target absent</option><option value="1">Class 1 / target present</option></select></label>
        <label className="form-field">Review status<select disabled={!canReview} value={form.review_status} onChange={event => update('review_status', event.target.value)}><option value="draft">Draft</option>{canReview && <><option value="reviewed">Reviewed</option><option value="rejected">Rejected</option></>}</select></label>
        <label className="form-field">Reference standard<select value={form.reference_standard} onChange={event => update('reference_standard', event.target.value)}>
          {form.source === 'synthetic' ? <option value="simulation">Simulation reference</option> : <><option value="unverified">Unverified</option><option value="dataset_label">Dataset reference label</option><option value="pathology">Pathology confirmation</option><option value="radiologist_consensus">Radiologist consensus</option></>}
        </select></label>
      </div>
      <label className="form-field">Review notes (no identifying information)<textarea maxLength={2000} rows={3} value={form.notes || ''} onChange={event => update('notes', event.target.value)} /></label>
    </fieldset>
    <p className="helper-text">A patient and an identical image must stay within one split. Only reviewed records with reference labels are exported. This records your reference evidence; it does not verify a clinical conclusion.</p>
    {error && <p role="alert" className="form-error">{error}</p>}
    <div className="sim-actions"><button className="btn btn-primary" disabled={saving} type="submit">{saving ? 'Saving…' : record ? 'Save revision' : 'Save annotation'}</button>{record && <button className="btn" type="button" disabled={saving} onClick={onCancel}>Cancel edit</button>}</div>
  </form>
}

export default function AnnotationReview({ selectedSample, uploadedFile, inferenceMode, samples, onSelectSample, onFileChange, onChangeMode, uploadPreview, session, capabilities }) {
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [editing, setEditing] = useState(null)
  const [formVersion, setFormVersion] = useState(0)
  const [fingerprint, setFingerprint] = useState(null)
  const imageHash = fingerprint && fingerprint.file === uploadedFile ? fingerprint.hash : null
  const hashError = fingerprint && fingerprint.file === uploadedFile ? fingerprint.error : null
  const [requests] = useState(createLatestRequest)
  const [exporting, setExporting] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    const result = await requests.run(signal => requestJson(`/api/annotations?limit=20&offset=${offset}`, { signal }))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    setItems(result.data.items || [])
    setTotal(result.data.total || 0)
  }, [offset, requests])
  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => { clearTimeout(timer); requests.cancel() }
  }, [load, requests])
  useEffect(() => {
    let cancelled = false
    if (!uploadedFile) return
    uploadedFile.arrayBuffer().then(buffer => crypto.subtle.digest('SHA-256', buffer)).then(digest => {
      if (!cancelled) setFingerprint({ file: uploadedFile, hash: [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('') })
    }).catch(() => {
      if (!cancelled) setFingerprint({ file: uploadedFile, error: 'Image fingerprinting requires a secure browser context (localhost or HTTPS).' })
    })
    return () => { cancelled = true }
  }, [uploadedFile])

  const synthetic = inferenceMode === 'preset'
  const context = synthetic ? { synthetic: true, sampleId: selectedSample?.id == null ? null : String(selectedSample.id), disease: selectedSample?.disease } :
    { synthetic: false, sampleId: imageHash ? `image-${imageHash.slice(0, 24)}` : null, imageHash }
  const ready = Boolean(context.sampleId)
  const saved = () => {
    setNotice('Annotation saved to the local database.')
    setEditing(null)
    setFormVersion(value => value + 1)
    load()
  }
  const exportReviewed = async () => {
    if (exporting) return
    setExporting(true)
    setError(null)
    try {
      const data = await requestJson('/api/annotations/export')
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      const link = document.createElement('a')
      link.href = url
      link.download = 'BlockMed_Reviewed_Annotation_Manifest.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) { setError(failure.message) }
    finally { setExporting(false) }
  }

  return <section className="section-card">
    <div className="section-header"><div className="section-title"><ClipboardCheck size={18} /><span>Annotation review & dataset manifest</span></div>{capabilities.export && <button className="btn" onClick={exportReviewed} disabled={exporting}><Download size={15} />{exporting ? 'Exporting…' : 'Export reviewed'}</button>}</div>
    <div className="panel-body">
      <p className="helper-text">Save binary reference labels with source, review evidence, and patient-level dataset splits. The registry stores metadata and image fingerprints in a local database; image files are not stored or included in exports.</p>
      {!capabilities.annotate && <p className="permission-note">Viewer access: saved annotation metadata is read-only.</p>}
      {capabilities.annotate && <>
      {!capabilities.review && <p className="permission-note">Researcher access: save draft annotations for a reviewer or administrator to assess.</p>}
      <div className="preset-chips"><button className={`preset-chip ${synthetic ? 'active' : ''}`} onClick={() => { setEditing(null); onChangeMode('preset') }}>Synthetic sample</button><button className={`preset-chip ${!synthetic ? 'active' : ''}`} onClick={() => { setEditing(null); onChangeMode('upload') }}>Research image</button></div>
      {synthetic ? <label className="form-field">Synthetic sample<select value={selectedSample?.id ?? ''} onChange={event => { setEditing(null); onSelectSample(samples.find(sample => String(sample.id) === event.target.value)) }}><option value="" disabled>Select a sample</option>{samples.map(sample => <option key={sample.id} value={sample.id}>{sample.label}</option>)}</select></label> : <div className="form-field"><label htmlFor="annotation-image">Research image (JPEG, PNG, WebP, max 10 MiB)</label><input id="annotation-image" type="file" accept="image/jpeg,image/png,image/webp" onChange={event => { setEditing(null); onFileChange(event) }} />{uploadPreview && <img className="upload-preview" src={uploadPreview} alt="Research image selected for annotation" />}{uploadedFile && <small>{uploadedFile.name} · {imageHash ? 'SHA-256 fingerprint ready' : 'Computing fingerprint…'}</small>}</div>}
      {hashError && <p role="alert" className="form-error">{hashError}</p>}
      {notice && <p role="status" className="save-notice">{notice}</p>}
      {editing || ready ? <AnnotationForm key={editing ? `edit-${editing.id}-${editing.revision}` : `${context.sampleId}-${formVersion}`} context={context} record={editing} onSaved={saved} onCancel={() => setEditing(null)} canReview={capabilities.review} session={session} /> : <p className="empty-state">Select a sample or image to create an annotation.</p>}
      </>}
      <div className="section-header"><h3>Saved annotations ({total})</h3><button className="btn" onClick={load} disabled={loading}>{loading ? 'Refreshing…' : 'Refresh'}</button></div>
      {error && <p role="alert" className="form-error">{error}</p>}
      <div className="table-scroll"><table className="google-table"><thead><tr><th>Sample</th><th>Source / group</th><th>Patient / site</th><th>Split</th><th>Label</th><th>Review</th><th>Recorded identity</th><th>Action</th></tr></thead><tbody>
        {items.map(item => <tr key={item.id}><td>{item.sample_id}</td><td>{item.source}<br />{item.disease}</td><td>{item.patient_id}<br />{item.hospital_id}</td><td>{item.split}</td><td>{item.reference_label ?? '—'}</td><td>{item.review_status}</td><td>{item.reviewed_by?.username || item.updated_by?.username || 'Unattributed legacy record'}<br /><small>{item.reviewer_authenticated ? 'Authenticated review' : 'No authenticated review'}</small></td><td>{capabilities.annotate && (capabilities.review || item.review_status === 'draft') ? <button className="btn" onClick={() => { setEditing(item); setNotice(null) }}>Edit</button> : 'Read only'}</td></tr>)}
        {!items.length && <tr><td colSpan={8}>{loading ? 'Loading annotations…' : 'No saved annotations on this page.'}</td></tr>}
      </tbody></table></div>
      <div className="pagination"><button className="btn" disabled={loading || offset === 0} onClick={() => setOffset(value => Math.max(0, value - 20))}>Previous</button><span>{total ? `${offset + 1}–${Math.min(offset + 20, total)} of ${total}` : '0 records'}</span><button className="btn" disabled={loading || offset + 20 >= total} onClick={() => setOffset(value => value + 20)}>Next</button></div>
    </div>
  </section>
}
