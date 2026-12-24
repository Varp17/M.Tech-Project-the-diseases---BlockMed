import { useCallback, useEffect, useState } from 'react'
import { UploadCloud, Eye } from 'lucide-react'
import { createLatestRequest, IMAGE_DISEASES, imageRequestContext, requestJson } from '../api'

const MODALITY_LABELS = {
  oncology: 'Histopathology',
  pulmonary: 'Chest radiograph',
  dermatology: 'Dermoscopy / skin image',
}

export default function ImageIntake({ diseases = [], session, capabilities, onIntakeChanged }) {
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState(null)
  const [offset, setOffset] = useState(0)
  const [statusFilter, setStatusFilter] = useState('all')
  const [diseaseFilter, setDiseaseFilter] = useState('all')
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [selectedRecord, setSelectedRecord] = useState(null)

  const [file, setFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [modality, setModality] = useState('pulmonary')
  const [disease, setDisease] = useState('pneumonia')
  const [source, setSource] = useState('dataset_image')
  const [split, setSplit] = useState('train')
  const [patientId, setPatientId] = useState('')
  const [hospitalId, setHospitalId] = useState('')
  const [datasetName, setDatasetName] = useState('')
  const [notes, setNotes] = useState('')

  const [requests] = useState(createLatestRequest)

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
  }, [previewUrl])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    const params = new URLSearchParams({ limit: '20', offset: String(offset) })
    if (statusFilter !== 'all') params.set('review_status', statusFilter)
    if (diseaseFilter !== 'all') params.set('disease', diseaseFilter)
    const result = await requests.run(signal => requestJson(`/api/intake/images?${params.toString()}`, { signal }))
    if (!result) return
    setLoading(false)
    if (result.error) {
      setError(result.error.message)
      return
    }
    setItems(result.data.items || [])
    setTotal(result.data.total || 0)
    setSummary(result.data.summary || null)
  }, [offset, statusFilter, diseaseFilter, requests])

  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => {
      clearTimeout(timer)
      requests.cancel()
    }
  }, [load, requests])

  const handleModalityChange = nextModality => {
    setModality(nextModality)
    setDisease(IMAGE_DISEASES[nextModality]?.[0] || '')
    setError(null)
  }

  const handleFileChange = event => {
    setError(null)
    setNotice(null)
    const picked = event.target.files?.[0]
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setPreviewUrl(null)
    setFile(null)
    if (!picked) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(picked.type)) {
      setError('Choose a JPEG, PNG, or WebP image.')
      event.target.value = ''
      return
    }
    if (picked.size === 0 || picked.size > 10 * 1024 * 1024) {
      setError('Choose a nonempty image of at most 10 MiB.')
      event.target.value = ''
      return
    }
    setFile(picked)
    setPreviewUrl(URL.createObjectURL(picked))
  }

  const handleSubmit = async event => {
    event.preventDefault()
    if (submitting || !capabilities.intake) return
    if (!file) {
      setError('Select a JPEG, PNG, or WebP research image first.')
      return
    }
    let context
    try {
      context = imageRequestContext(modality, disease)
    } catch (validationError) {
      setError(validationError.message)
      return
    }
    setSubmitting(true)
    setError(null)
    setNotice(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('modality', context.modality)
      formData.append('disease', context.disease)
      formData.append('source', source)
      formData.append('split', split)
      formData.append('patient_id', patientId.trim())
      formData.append('hospital_id', hospitalId.trim())
      formData.append('dataset_name', datasetName.trim())
      formData.append('notes', notes.trim())

      const created = await requestJson('/api/intake/images', { method: 'POST', body: formData })
      setNotice(
        `Saved ${created.sample_id} as pending_review (SHA-256 ${created.image_sha256.slice(0, 12)}…). ` +
        'Not eligible for training until independent label review.'
      )
      setFile(null)
      if (previewUrl) URL.revokeObjectURL(previewUrl)
      setPreviewUrl(null)
      setNotes('')
      setSelectedRecord(created)
      setOffset(0)
      await load()
      if (onIntakeChanged) onIntakeChanged()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="section-card" aria-label="Local research image intake">
      <div className="section-header">
        <div className="section-title">
          <UploadCloud size={18} color="var(--google-blue)" />
          <span>Research image intake</span>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          {summary && (
            <span className="helper-text" style={{ margin: 0 }}>
              {summary.total} stored · {summary.pending_review} pending review · {summary.training_eligible} training-eligible
            </span>
          )}
          <button className="btn" onClick={load} disabled={loading}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </div>

      <div className="panel-body">
        <p className="helper-text">
          Submit de-identified public or local research images for dataset intake. Uploads are checked for format, dimensions, size (max 10 MiB), and duplicate content/pixels, EXIF-stripped before local PNG storage, and recorded as <strong>pending_review</strong> with provenance. Ingested images stay ineligible for training until reviewed. Inference-only uploads in Model exploration are never stored here.
        </p>

        {!capabilities.intake && (
          <p className="permission-note">
            Viewer access: research intake records are read-only. A researcher, reviewer, or administrator account is required to submit images.
          </p>
        )}

        {capabilities.intake && (
          <form onSubmit={handleSubmit} className="annotation-form">
            <h3>Submit research image for review</h3>
            <p className="helper-text">
              {session.auth_enabled
                ? `Provenance will attribute submission to ${session.user.username} (${session.user.role}). Use pseudonymous IDs only.`
                : 'Development mode: attribution uses local development identity. Use pseudonymous IDs only.'}
            </p>
            <fieldset disabled={submitting}>
              <label className="upload-dropzone file-picker" htmlFor="intake-image-input">
                <input
                  id="intake-image-input"
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={handleFileChange}
                />
                {previewUrl ? (
                  <img className="upload-preview" src={previewUrl} alt="Selected image for research intake" />
                ) : (
                  <UploadCloud size={28} color="var(--google-blue)" />
                )}
                <span>
                  {file
                    ? `${file.name} (${(file.size / 1024).toFixed(1)} KiB)`
                    : 'Choose JPEG, PNG, or WebP image (min 16×16 px, max 10 MiB)'}
                </span>
              </label>

              <div className="form-grid">
                <label className="form-field">
                  Modality
                  <select value={modality} onChange={event => handleModalityChange(event.target.value)}>
                    {Object.entries(MODALITY_LABELS).map(([key, label]) => (
                      <option key={key} value={key}>{label}</option>
                    ))}
                  </select>
                </label>

                <label className="form-field">
                  Disease group
                  <select value={disease} onChange={event => setDisease(event.target.value)}>
                    {(IMAGE_DISEASES[modality] || []).map(key => (
                      <option key={key} value={key}>
                        {diseases.find(item => item.key === key)?.name || key.replaceAll('_', ' ')}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="form-field">
                  Image source
                  <select value={source} onChange={event => setSource(event.target.value)}>
                    <option value="dataset_image">Public benchmark / dataset image</option>
                    <option value="user_image">Local research site image</option>
                  </select>
                </label>

                <label className="form-field">
                  Target dataset split
                  <select value={split} onChange={event => setSplit(event.target.value)}>
                    <option value="train">Training</option>
                    <option value="validation">Validation</option>
                    <option value="test">Held-out test</option>
                  </select>
                </label>

                <label className="form-field">
                  Patient pseudonym
                  <input
                    required
                    pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,127}"
                    maxLength={128}
                    placeholder="e.g. subj-pneum-001"
                    value={patientId}
                    onChange={event => setPatientId(event.target.value)}
                  />
                </label>

                <label className="form-field">
                  Hospital / site pseudonym
                  <input
                    required
                    pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,63}"
                    maxLength={64}
                    placeholder="e.g. site-a"
                    value={hospitalId}
                    onChange={event => setHospitalId(event.target.value)}
                  />
                </label>

                <label className="form-field">
                  Dataset / collection name (optional)
                  <input
                    maxLength={128}
                    placeholder="e.g. PneumoniaMNIST"
                    value={datasetName}
                    onChange={event => setDatasetName(event.target.value)}
                  />
                </label>
              </div>

              <label className="form-field">
                Provenance notes (no identifying information)
                <textarea
                  rows={2}
                  maxLength={2000}
                  value={notes}
                  onChange={event => setNotes(event.target.value)}
                />
              </label>
            </fieldset>

            <div className="sim-actions">
              <button className="btn btn-primary" type="submit" disabled={submitting || !file}>
                {submitting ? 'Validating & storing…' : 'Submit for pending review'}
              </button>
            </div>
          </form>
        )}

        {error && <p role="alert" className="form-error">{error}</p>}
        {notice && <p role="status" className="save-notice">{notice}</p>}

        <div className="section-header" style={{ paddingLeft: 0, paddingRight: 0 }}>
          <h3>Intake queue ({total})</h3>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <select
              aria-label="Filter intake review status"
              className="attack-select"
              value={statusFilter}
              onChange={event => { setOffset(0); setStatusFilter(event.target.value) }}
            >
              <option value="all">All statuses</option>
              <option value="pending_review">Pending review</option>
            </select>
            <select
              aria-label="Filter intake disease group"
              className="attack-select"
              value={diseaseFilter}
              onChange={event => { setOffset(0); setDiseaseFilter(event.target.value) }}
            >
              <option value="all">All diseases</option>
              <option value="breast_cancer">Breast cancer</option>
              <option value="tuberculosis">Tuberculosis</option>
              <option value="pneumonia">Pneumonia</option>
              <option value="melanoma">Melanoma</option>
            </select>
          </div>
        </div>

        <div className="table-scroll">
          <table className="google-table">
            <thead>
              <tr>
                <th>Sample / ID</th>
                <th>Disease & Source</th>
                <th>Patient / Site</th>
                <th>Split</th>
                <th>Image Spec & SHA-256</th>
                <th>Status & Training</th>
                <th>Inspect</th>
              </tr>
            </thead>
            <tbody>
              {items.map(item => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.sample_id}</strong>
                    <br />
                    <small className="font-mono">{item.original_filename}</small>
                  </td>
                  <td>
                    {item.disease}
                    <br />
                    <small>{item.source} · {item.dataset_name}</small>
                  </td>
                  <td>
                    {item.patient_id}
                    <br />
                    <small>{item.hospital_id}</small>
                  </td>
                  <td>{item.split}</td>
                  <td>
                    {item.width}×{item.height} ({item.detected_format}, EXIF stripped)
                    <br />
                    <small className="font-mono">{String(item.image_sha256 || '—').slice(0, 16)}…</small>
                  </td>
                  <td>
                    <strong>{item.review_status}</strong>
                    <br />
                    <small>{item.training_eligible ? 'Eligible' : 'Excluded until reviewed'}</small>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => setSelectedRecord(previous => (previous?.id === item.id ? null : item))}
                    >
                      <Eye size={14} />
                      <span>{selectedRecord?.id === item.id ? 'Hide' : 'Inspect'}</span>
                    </button>
                  </td>
                </tr>
              ))}
              {!items.length && (
                <tr>
                  <td colSpan={7}>
                    {loading ? 'Loading intake records…' : 'No research images ingested yet.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {total > 20 && (
          <div className="pagination">
            <button className="btn" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>
              Previous
            </button>
            <span>Showing {offset + 1}–{Math.min(total, offset + items.length)} of {total}</span>
            <button className="btn" disabled={offset + 20 >= total} onClick={() => setOffset(offset + 20)}>
              Next
            </button>
          </div>
        )}

        {selectedRecord && (
          <div className="prediction-card" role="region" aria-label="Selected intake record details">
            <div className="section-header" style={{ padding: '0 0 12px 0' }}>
              <h3>Provenance detail · {selectedRecord.sample_id}</h3>
              <button type="button" className="btn" onClick={() => setSelectedRecord(null)}>Close</button>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '18px', alignItems: 'flex-start' }}>
              <img
                className="upload-preview"
                src={`/api/intake/images/${encodeURIComponent(selectedRecord.id)}/image`}
                alt={`Stored EXIF-scrubbed image for ${selectedRecord.sample_id}`}
              />
              <pre className="metadata-json" style={{ flex: '1 1 360px', margin: 0 }}>
                {JSON.stringify(selectedRecord.provenance, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
