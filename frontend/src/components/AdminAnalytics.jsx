import { useEffect, useState } from 'react'
import { requestJson } from '../api'
import './ResearchAnalytics.css'

const names = { pneumoniamnist: 'PneumoniaMNIST', dermamnist: 'DermaMNIST' }
const pct = value => Number.isFinite(value) ? (value * 100).toFixed(2) + '%' : '—'
const number = value => Number.isFinite(value) ? value.toFixed(4) : '—'
const date = value => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleString() : 'Not recorded'
const active = status => ['queued', 'preparing_dataset', 'running', 'validating'].includes(status)

function Curve({ rows, series, title, fraction = false }) {
  const valid = rows.filter(row => series.some(([key]) => Number.isFinite(row[key])))
  if (!valid.length) return <p className="ra-muted">No recorded values for this chart.</p>
  const values = valid.flatMap(row => series.map(([key]) => row[key]).filter(Number.isFinite))
  const max = fraction ? 1 : Math.max(...values, 0.001) * 1.1
  const x = i => 48 + i * 500 / Math.max(valid.length - 1, 1)
  const y = v => 150 - Math.max(0, Math.min(v / max, 1)) * 130
  return <figure className="ra-curve">
    <figcaption>{title}</figcaption>
    <svg viewBox="0 0 570 184" role="img" aria-label={title + ' by epoch'}>
      {[0, 0.5, 1].map(t => <g key={t}>
        <line x1="48" x2="548" y1={y(t * max)} y2={y(t * max)} stroke="#dbe3ed" />
        <text x="42" y={y(t * max) + 4} textAnchor="end" fontSize="11">{fraction ? Math.round(t * 100) + '%' : (t * max).toFixed(2)}</text>
      </g>)}
      {series.map(([key, label, color]) => <g key={key}>
        {valid.map((row, i) => Number.isFinite(row[key]) && <circle key={i} cx={x(i)} cy={y(row[key])} r="3" fill={color}><title>{label + ': ' + row[key]}</title></circle>)}
        <polyline fill="none" stroke={color} strokeWidth="2" points={valid.map((row, i) => Number.isFinite(row[key]) ? x(i) + ',' + y(row[key]) : '').filter(Boolean).join(' ')} />
      </g>)}
      <text x="48" y="172" fontSize="11">{valid[0].epoch ?? 1}</text>
      <text x="548" y="172" fontSize="11" textAnchor="end">{valid.at(-1).epoch ?? valid.length}</text>
      <text x="298" y="180" fontSize="10" textAnchor="middle">Epoch</text>
    </svg>
    <div className="ra-legend">{series.map(([key, label, color]) => <span key={key}><i style={{ background: color }} />{label}</span>)}</div>
  </figure>
}

function Gallery() {
  const [dataset, setDataset] = useState('dermamnist')
  const [split, setSplit] = useState('train')
  const [limit, setLimit] = useState(25)
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    requestJson('/api/research/public-images?dataset=' + dataset + '&split=' + split + '&offset=' + offset + '&limit=' + limit, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { setData(result); setError('') } })
      .catch(e => { if (!controller.signal.aborted) { setData(null); setError(e.message) } })
    return () => controller.abort()
  }, [dataset, split, limit, offset])
  const current = data && data.dataset === dataset && data.split === split ? data : null
  return <section className="ra-card">
    <h3>Public dataset image explorer</h3>
    <p className="ra-muted">Browse original public source images. Deduplication can change membership in a model’s actual training split.</p>
    <div className="ra-controls">
      <label>Dataset <select value={dataset} onChange={e => { setDataset(e.target.value); setOffset(0); setData(null) }}>{Object.entries(names).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label>Split <select value={split} onChange={e => { setSplit(e.target.value); setOffset(0); setData(null) }}><option value="train">Train</option><option value="val">Validation</option><option value="test">Test</option></select></label>
      <label>Show <select value={limit} onChange={e => { setLimit(Number(e.target.value)); setOffset(0); setData(null) }}>{[25, 50, 100, 500, 1000].map(n => <option key={n} value={n}>{n}</option>)}</select></label>
    </div>
    {error && <p role="alert">{error}</p>}
    {!current && !error && <p>Loading images…</p>}
    <div className="ra-gallery" style={{ maxHeight: '640px', overflowY: 'auto', paddingRight: '4px' }}>{current?.items.map(item => <figure key={item.index}><img src={item.image} alt={names[dataset] + ' sample ' + item.index + ', ' + item.label} /><figcaption>#{item.index} · {item.label}</figcaption></figure>)}</div>
    <div className="ra-controls">
      <button disabled={offset === 0} onClick={() => { setOffset(Math.max(0, offset - limit)); setData(null) }}>Previous</button>
      <span>{current ? (current.total ? offset + 1 : 0) + '–' + Math.min(offset + current.items.length, current.total) + ' of ' + current.total : '—'}</span>
      <button disabled={!current || offset + limit >= current.total} onClick={() => { setOffset(offset + limit); setData(null) }}>Next</button>
    </div>
  </section>
}

function IntakeGallery() {
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let controller
    const refresh = async () => {
      if (document.hidden || controller) return
      controller = new AbortController()
      try {
        const result = await requestJson('/api/intake/images?limit=12&offset=' + offset + (status ? '&review_status=' + status : ''), { signal: controller.signal })
        if (!controller.signal.aborted) { setData(result); setError('') }
      } catch (e) { if (!controller.signal.aborted) setError(e.message) }
      finally { controller = null }
    }
    refresh()
    const timer = setInterval(refresh, 10000)
    document.addEventListener('visibilitychange', refresh)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', refresh); controller?.abort() }
  }, [status, offset])
  return <section className="ra-card"><h3>Live intake image pipeline</h3>
    <p className="ra-muted">Locally submitted images and their current review state. A training-eligible image may still await inclusion in a snapshot and training job.</p>
    <div className="ra-controls"><label>Review state <select value={status} onChange={e => { setStatus(e.target.value); setOffset(0); setData(null) }}><option value="">All states</option>{['pending_review', 'under_review', 'approved', 'revision_required', 'rejected', 'withdrawn'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label></div>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p>Loading intake…</p>}
    {data?.total === 0 && <p className="ra-muted">No images in this view.</p>}
    <div className="ra-gallery">{data?.items.map(item => <figure key={item.id}>
      <img loading="lazy" src={'/api/intake/images/' + encodeURIComponent(item.id) + '/image'} alt={'Research intake ' + item.id} />
      <figcaption>{item.disease} · {item.review_status?.replaceAll('_', ' ')}<br />{date(item.submitted_at)}</figcaption>
    </figure>)}</div>
    <div className="ra-controls"><button disabled={!offset} onClick={() => { setOffset(Math.max(0, offset - 12)); setData(null) }}>Previous</button><span>{data ? (data.total ? offset + 1 : 0) + '–' + Math.min(offset + 12, data.total) + ' of ' + data.total : '—'}</span><button disabled={!data || offset + 12 >= data.total} onClick={() => { setOffset(offset + 12); setData(null) }}>Next</button></div>
  </section>
}

function SnapshotGallery({ snapshotId }) {
  const [snapshot, setSnapshot] = useState(null)
  const [error, setError] = useState('')
  const [split, setSplit] = useState('train')
  const [offset, setOffset] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    requestJson('/api/governance/snapshots/' + encodeURIComponent(snapshotId), { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { setSnapshot(result); setError('') } })
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [snapshotId])
  const records = (snapshot?.records || []).filter(r => r.split === split)
  return <div className="ra-snapshot"><h4>Selected run · snapshot images</h4>
    <p className="ra-muted">Snapshot membership and labels are recorded at creation. Test images are held out of training. A withdrawn image may no longer be available.</p>
    <div className="ra-controls"><label>Partition <select value={split} onChange={e => { setSplit(e.target.value); setOffset(0) }}><option value="train">Train</option><option value="validation">Validation</option><option value="test">Test</option></select></label></div>
    {error && <p role="alert">{error}</p>}
    {!snapshot && !error && <p>Loading snapshot…</p>}
    {snapshot && !records.length && <p className="ra-muted">No records in this partition.</p>}
    <div className="ra-gallery">{records.slice(offset, offset + 12).map(r => <figure key={r.id}>
      <img loading="lazy" src={'/api/intake/images/' + encodeURIComponent(r.id) + '/image'} alt={'Snapshot image ' + r.id} />
      <figcaption>Label {r.reference_label} · revision {r.revision}</figcaption>
    </figure>)}</div>
    <div className="ra-controls"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</button><span>{records.length ? offset + 1 : 0}–{Math.min(offset + 12, records.length)} of {records.length}</span><button disabled={offset + 12 >= records.length} onClick={() => setOffset(offset + 12)}>Next</button></div>
  </div>
}

export default function AdminAnalytics() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [model, setModel] = useState('all')
  const [run, setRun] = useState('')
  const [day, setDay] = useState('')
  useEffect(() => {
    let controller
    const refresh = async () => {
      if (document.hidden || controller) return
      controller = new AbortController()
      try {
        const result = await requestJson('/api/research/insights', { signal: controller.signal })
        if (!controller.signal.aborted) { setData(result); setError('') }
      } catch (e) { if (!controller.signal.aborted) setError(e.message) }
      finally { controller = null }
    }
    refresh()
    const timer = setInterval(refresh, 5000)
    document.addEventListener('visibilitychange', refresh)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', refresh); controller?.abort() }
  }, [])
  const models = (data?.models || []).filter(m => model === 'all' || m.dataset === model)
  const modelJobs = (data?.jobs || []).filter(j => model === 'all' || (model === 'pneumoniamnist' ? j.disease === 'pneumonia' : ['skin_lesion', 'derma', 'melanoma'].includes(j.disease)))
  const jobs = modelJobs.filter(j => !day || (j.created_at || '').slice(0, 10) === day)
  const selected = jobs.find(j => j.id === run) || jobs[0]
  const days = [...new Set(modelJobs.map(j => j.created_at?.slice(0, 10)).filter(Boolean))].sort()
  const dermHistory = models.find(m => m.dataset === 'dermamnist')?.evaluation?.history || []
  const daily = Object.values(jobs.filter(j => j.status === 'completed' && j.completed_at).reduce((groups, j) => {
    const last = (j.history || []).find(h => h.epoch === j.metrics?.best_epoch) || (j.history || []).at(-1)
    if (!Number.isFinite(last?.val_accuracy)) return groups
    const key = j.completed_at.slice(0, 10) + ' · ' + j.disease
    groups[key] ||= { key, sum: 0, count: 0 }
    groups[key].sum += last.val_accuracy
    groups[key].count++
    return groups
  }, {})).sort((a, b) => a.key.localeCompare(b.key))
  return <div className="ra">
    <section className="ra-card">
      <div className="ra-heading"><div><h2>Research analytics</h2><p className="ra-muted">Saved benchmark evidence and live training activity · refreshes every 5 seconds</p></div><span className="ra-badge">{error ? 'Stale / unavailable' : data ? 'Connected' : 'Connecting'}</span></div>
      {error && <p role="alert">Unable to refresh: {error}. Previously loaded values may be stale.</p>}
      <div className="ra-controls"><label>Model / dataset <select value={model} onChange={e => { setModel(e.target.value); setRun(''); setDay('') }}><option value="all">All models</option>{Object.entries(names).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label></div>
      <div className="ra-kpis">
        {[['Saved evaluations', models.filter(m => m.available).length], ['Recorded jobs', jobs.length], ['Active jobs', jobs.filter(j => active(j.status)).length], ['Recorded training days', days.length]].map(([label, value]) => <div key={label}><small>{label}</small><strong>{data ? value : '—'}</strong></div>)}
      </div>
    </section>
    <section className="ra-card"><h3>Model evaluation comparison</h3><p className="ra-muted">Saved benchmark results. Different tasks and class balances limit direct comparison.</p>
      <div className="ra-table"><table><thead><tr><th>Model</th><th>Test n</th><th>Accuracy</th><th>F1</th><th>Other metrics</th><th>Recorded</th></tr></thead><tbody>
        {models.map(m => { const e = m.evaluation; const t = e?.test || e?.evaluation; return <tr key={m.dataset}><td>{m.artifact}</td><td>{t?.sample_count ?? m.split_audit?.splits?.test?.images ?? '—'}</td><td>{pct(t?.accuracy)}<div className="ra-bar"><i style={{ width: (t?.accuracy || 0) * 100 + '%' }} /></div></td><td>{pct(t?.macro_f1 ?? t?.f1_score)}</td><td>{t?.auroc != null ? 'AUROC ' + number(t.auroc) : 'Macro F1'}</td><td>{date(e?.generated_at)}</td></tr> })}
      </tbody></table></div>
      {models.filter(m => m.evaluation?.evaluation_role).map(m => <p key={m.dataset} className="ra-muted">{m.artifact}: {m.evaluation.evaluation_role}</p>)}
    </section>
    <section className="ra-card"><h3>Dataset partition accounting</h3>
      <p className="ra-muted">Counts from each saved model’s split audit, after recorded deduplication and exclusions.</p>
      <div className="ra-table"><table><thead><tr><th>Dataset</th><th>Train</th><th>Validation</th><th>Test</th><th>Patient identity verified</th></tr></thead><tbody>
        {models.map(m => <tr key={m.dataset}><td>{names[m.dataset]}</td>{['train', 'val', 'test'].map(s => <td key={s}>{m.split_audit?.splits?.[s]?.images ?? '—'}</td>)}<td>{m.split_audit?.patient_identity_verified == null ? 'Unknown' : m.split_audit.patient_identity_verified ? 'Yes' : 'No'}</td></tr>)}
      </tbody></table></div>
    </section>
    <section className="ra-card"><h3>Training pipeline &amp; history</h3><p className="ra-muted">Daily counts use recorded UTC job creation dates. Only the latest 200 jobs are included.</p>
      <div className="ra-kpis">
        {[['Submitted', data?.intake?.total], ['Pending review', data?.intake?.pending_review], ['Training eligible', data?.intake?.training_eligible], ['Failed jobs', data ? modelJobs.filter(j => j.status === 'failed').length : null], ['Server CPU', data?.usage?.process_cpu_percent == null ? null : data.usage.process_cpu_percent + '%']].map(([label, value]) => <div key={label}><small>{label}</small><strong>{value ?? '—'}</strong></div>)}
      </div>
      <p className="ra-muted">CPU covers this server process, including training threads. 100% equals one logical CPU. GPU utilization is not measured.</p>
      <div className="ra-controls"><label>Day (UTC) <select value={day} onChange={e => { setDay(e.target.value); setRun('') }}><option value="">All recorded days</option>{days.map(d => <option key={d}>{d}</option>)}</select></label></div>
      <div className="ra-days">{days.map(d => <div key={d}><span>{d}</span><i style={{ width: modelJobs.filter(j => j.created_at?.startsWith(d)).length * 100 / Math.max(1, modelJobs.length) + '%' }} /><strong>{modelJobs.filter(j => j.created_at?.startsWith(d)).length}</strong></div>)}</div>
      {!jobs.length ? <p className="ra-muted">No matching recorded jobs. Daily accuracy is unavailable without a dated evaluation.</p> :
        <div className="ra-table"><table><thead><tr><th>Run</th><th>Model</th><th>Created</th><th>Status</th><th>Epoch</th><th>Elapsed</th></tr></thead><tbody>{jobs.map(j => <tr key={j.id}><td><button onClick={() => setRun(j.id)}>{j.id.slice(0, 8)}</button></td><td>{j.disease}</td><td>{date(j.created_at)}</td><td>{j.status}</td><td>{j.current_epoch}/{j.total_epochs}</td><td>{j.elapsed_seconds ?? '—'} s</td></tr>)}</tbody></table></div>}
      {selected && <><h4>Run {selected.id.slice(0, 8)} · {selected.status}</h4><Curve title="Training and validation accuracy" rows={selected.history || []} fraction series={[['train_accuracy', 'Train', '#2563eb'], ['val_accuracy', 'Validation', '#059669']]} /><Curve title="Training and validation loss" rows={selected.history || []} series={[['train_loss', 'Train', '#2563eb'], ['val_loss', 'Validation', '#dc6b28']]} /><p className="ra-muted">Device: {selected.resource_usage?.device || 'Not reported'}. Utilization is shown only when measured by the training process.</p></>}
      {selected?.snapshot_id && <SnapshotGallery key={selected.snapshot_id} snapshotId={selected.snapshot_id} />}
    </section>
    <section className="ra-card"><h3>Daily validation accuracy by model</h3>
      <p className="ra-muted">Mean validation accuracy of the best recorded epoch per completed run, grouped by UTC completion date and disease. Runs lacking validation history are excluded.</p>
      {daily.length ? <div className="ra-daily">{daily.map(d => <div key={d.key}><span>{d.key}</span><div className="ra-bar"><i style={{ width: d.sum / d.count * 100 + '%' }} /></div><strong>{pct(d.sum / d.count)}</strong><small>{d.count} run(s)</small></div>)}</div> : <p className="ra-muted">No dated completed runs with validation accuracy recorded.</p>}
    </section>
    {dermHistory.length > 0 && <section className="ra-card"><h3>DermaMNIST saved training history</h3><Curve title="Validation accuracy and macro F1" rows={dermHistory} fraction series={[['val_accuracy', 'Accuracy', '#2563eb'], ['val_macro_f1', 'Macro F1', '#059669']]} /><Curve title="Training loss" rows={dermHistory} series={[['train_loss', 'Loss', '#dc6b28']]} /></section>}
    {models.filter(m => m.evaluation?.test?.per_class).map(m => <section className="ra-card" key={m.dataset}><h3>{names[m.dataset]} · class-level evaluation</h3>
      <div className="ra-table"><table><thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr></thead><tbody>{Object.entries(m.evaluation.test.per_class).map(([key, v]) => <tr key={key}><td>{v.label || key}</td><td>{pct(v.precision)}</td><td>{pct(v.recall)}</td><td>{pct(v.f1 ?? v.f1_score)}</td><td>{v.support ?? '—'}</td></tr>)}</tbody></table></div>
      {m.evaluation.test.confusion_matrix && <><h4>Confusion matrix</h4><p className="ra-muted">Rows are reference classes, columns are predictions.</p><div className="ra-table"><table><thead><tr><th>Actual / Predicted</th>{(m.evaluation.test.class_names || []).map(c => <th key={c}>{c}</th>)}</tr></thead><tbody>{m.evaluation.test.confusion_matrix.map((row, i) => <tr key={i}><th>{m.evaluation.test.class_names?.[i] || i}</th>{row.map((v, j) => <td key={j} style={{ background: i === j ? '#d9f3e7' : '#f4f7fb' }}>{v}</td>)}</tr>)}</tbody></table></div></>}
    </section>)}
    <Gallery />
    <IntakeGallery />
  </div>
}
