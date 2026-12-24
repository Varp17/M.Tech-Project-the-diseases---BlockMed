import { useCallback, useEffect, useState } from 'react'
import { Cpu, Play, Square, RefreshCw, Clock, CheckCircle2 } from 'lucide-react'
import { createLatestRequest, jsonPost, requestJson } from '../api'

function MetricChart({ title, seriesA, seriesB, labelA, labelB, colorA = '#1a73e8', colorB = '#1e8e3e' }) {
  if (!seriesA?.length) return null
  const w = 320
  const h = 110
  const pad = 18
  const all = [...seriesA, ...(seriesB || [])].filter(v => typeof v === 'number' && Number.isFinite(v))
  const min = all.length ? Math.min(...all) : 0
  const max = all.length ? Math.max(...all) : 1
  const span = Math.max(1e-4, max - min)

  const toPoints = arr =>
    arr.map((val, idx) => {
      const x = arr.length === 1 ? w / 2 : pad + (idx / (arr.length - 1)) * (w - 2 * pad)
      const y = h - pad - ((val - min) / span) * (h - 2 * pad)
      return `${x.toFixed(1)},${y.toFixed(1)}`
    }).join(' ')

  return (
    <div style={{ flex: '1 1 260px', padding: '10px', border: '1px solid var(--border-light)', borderRadius: '8px', background: 'var(--bg-surface)' }}>
      <div style={{ fontSize: '0.78rem', fontWeight: 700, marginBottom: '6px' }}>{title}</div>
      <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', height: 'auto', display: 'block' }} role="img" aria-label={title}>
        <line x1={pad} y1={h - pad} x2={w - pad} y2={h - pad} stroke="#dadce0" strokeWidth="1" />
        <line x1={pad} y1={pad} x2={pad} y2={h - pad} stroke="#dadce0" strokeWidth="1" />
        <polyline fill="none" stroke={colorA} strokeWidth="2" points={toPoints(seriesA)} />
        {seriesB?.length > 0 && <polyline fill="none" stroke={colorB} strokeWidth="2" points={toPoints(seriesB)} />}
      </svg>
      <div style={{ display: 'flex', gap: '12px', fontSize: '0.72rem', marginTop: '4px', color: 'var(--text-secondary)' }}>
        <span style={{ color: colorA }}>● {labelA}: {seriesA[seriesA.length - 1]}</span>
        {seriesB?.length > 0 && <span style={{ color: colorB }}>● {labelB}: {seriesB[seriesB.length - 1]}</span>}
      </div>
    </div>
  )
}

export default function TrainingCenter({ capabilities }) {
  const [readiness, setReadiness] = useState(null)
  const [jobs, setJobs] = useState([])
  const [scheduler, setScheduler] = useState(null)
  const [schedHistory, setSchedHistory] = useState([])
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const [snapshotId, setSnapshotId] = useState('')
  const [architecture, setArchitecture] = useState('blockmed_spatial_cnn_v2')
  const [parentModelId, setParentModelId] = useState('')
  const [epochs, setEpochs] = useState(4)
  const [batchSize, setBatchSize] = useState(16)
  const [learningRate, setLearningRate] = useState('0.001')
  const [seed, setSeed] = useState(42)

  const [triggerMode, setTriggerMode] = useState('threshold')
  const [threshold, setThreshold] = useState(50)
  const [intervalMins, setIntervalMins] = useState(15)
  const [minHours, setMinHours] = useState(24)

  const [requests] = useState(createLatestRequest)

  const load = useCallback(async () => {
    setLoading(true)
    const result = await requests.run(signal => Promise.all([
      requestJson('/api/training/readiness', { signal }),
      requestJson('/api/training/jobs?limit=25', { signal }),
      requestJson('/api/scheduler/status', { signal }),
      requestJson('/api/scheduler/history?limit=15', { signal }),
    ]))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    setReadiness(result.data[0])
    setJobs(result.data[1].items || [])
    const schedData = result.data[2]
    setScheduler(schedData)
    setSchedHistory(result.data[3].items || [])
    if (schedData?.config && !busy) {
      setTriggerMode(schedData.config.trigger_mode)
      setThreshold(schedData.config.new_image_threshold)
      setIntervalMins(schedData.config.check_interval_minutes)
      setMinHours(schedData.config.min_hours_between_jobs)
    }
    const snaps = result.data[0].snapshots || []
    if (!snapshotId && snaps.length) {
      const validSnap = snaps.find(s => !s.invalidated)
      if (validSnap) setSnapshotId(validSnap.id)
    }
  }, [requests, snapshotId, busy])

  useEffect(() => {
    const t = setTimeout(load, 0)
    const interval = setInterval(load, 3000)
    return () => { clearTimeout(t); clearInterval(interval); requests.cancel() }
  }, [load, requests])

  const startTraining = async event => {
    event.preventDefault()
    if (busy || !snapshotId) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await requestJson('/api/training/jobs', jsonPost({
        snapshot_id: snapshotId,
        disease: 'pneumonia',
        architecture,
        parent_model_id: parentModelId.trim() || null,
        epochs: Number(epochs),
        batch_size: Number(batchSize),
        learning_rate: Number(learningRate),
        seed: Number(seed),
      }))
      setNotice(`Started training job ${created.id.slice(0, 8)}… (${created.status}).`)
      await load()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const cancelJob = async jobId => {
    setError(null)
    try {
      await requestJson(`/api/training/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' })
      setNotice(`Cancellation requested for job ${jobId.slice(0, 8)}…`)
      await load()
    } catch (failure) {
      setError(failure.message)
    }
  }

  const toggleScheduler = async enable => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await requestJson(enable ? '/api/scheduler/enable' : '/api/scheduler/disable', { method: 'POST' })
      setNotice(enable ? 'Automatic training scheduler enabled.' : 'Automatic training scheduler disabled.')
      await load()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const saveSchedulerConfig = async event => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await requestJson('/api/scheduler/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          trigger_mode: triggerMode,
          new_image_threshold: Number(threshold),
          check_interval_minutes: Number(intervalMins),
          min_hours_between_jobs: Number(minHours),
          disease: 'pneumonia',
          auto_activate: false,
        }),
      })
      setNotice('Scheduler configuration saved.')
      await load()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const runDryRun = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await requestJson('/api/scheduler/dry-run', { method: 'POST' })
      setNotice(`Dry-run: ${res.decision?.reason || 'Completed'}`)
      await load()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  const gov = readiness?.governance
  const snapshots = readiness?.snapshots || []
  const activeJob = jobs.find(j => ['queued', 'preparing_dataset', 'running', 'validating'].includes(j.status))
  const chartJob = activeJob || jobs.find(j => j.history?.length > 0)
  const completedCandidates = jobs.filter(j => j.status === 'completed' && j.candidate_model_id)

  const sReadiness = scheduler?.readiness
  const pct = sReadiness ? Math.min(100, Math.round((sReadiness.new_approved_images / Math.max(1, sReadiness.threshold)) * 100)) : 0

  return (
    <section className="section-card" aria-label="Research image training center">
      <div className="section-header">
        <div className="section-title">
          <Cpu size={18} color="var(--google-blue)" />
          <span>Training Center & Continuous Learning</span>
        </div>
        <button className="btn" onClick={load} disabled={loading}>
          <RefreshCw size={14} /> {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      <div className="panel-body">
        <p className="helper-text">
          Manage automatic and manual research image training from verified dataset snapshots. Candidate models are stored under <code>artifacts/candidates/</code> and never automatically replace the active model.
        </p>

        {error && <p role="alert" className="form-error">{error}</p>}
        {notice && <p role="status" className="save-notice">{notice}</p>}

        {/* Continuous Learning Scheduler */}
        {scheduler && (
          <div className="annotation-form">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
              <h3><Clock size={16} /> Continuous learning scheduler ({scheduler.scheduler_state})</h3>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                {capabilities.simulate && (
                  <button type="button" className="btn" disabled={busy} onClick={runDryRun}>Dry-run readiness</button>
                )}
                {capabilities.administer && (
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => toggleScheduler(!scheduler.enabled)}>
                    {scheduler.enabled ? 'Disable auto-training' : 'Enable auto-training'}
                  </button>
                )}
              </div>
            </div>

            <div style={{ fontSize: '0.84rem', marginTop: '10px' }}>
              <p>
                <strong>New approved images:</strong> {sReadiness?.new_approved_images ?? 0} / {sReadiness?.threshold ?? 50} ({pct}%) ·{' '}
                <strong>Approved train:</strong> {sReadiness?.approved_training_images ?? 0} ·{' '}
                <strong>Validation:</strong> {sReadiness?.validation_images ?? 0} ·{' '}
                <strong>Pending review:</strong> {sReadiness?.pending_review ?? 0} ·{' '}
                <strong>Excluded:</strong> {sReadiness?.excluded_records ?? 0}
              </p>
              <div className="prob-bar-container" aria-hidden="true">
                <div className="prob-bar-fill" style={{ width: `${pct}%`, background: pct >= 100 ? 'var(--google-green)' : 'var(--google-blue)' }} />
              </div>
              <p>
                <strong>Current decision:</strong> {scheduler.state?.last_decision || '—'} ·{' '}
                <strong>Last check:</strong> {scheduler.state?.last_check_at || 'Never'} ·{' '}
                <strong>Last candidate:</strong> {scheduler.state?.last_successful_candidate_id ? `${scheduler.state.last_successful_candidate_id.slice(0, 22)}…` : 'None'}
              </p>
            </div>

            {capabilities.administer && (
              <form onSubmit={saveSchedulerConfig} style={{ marginTop: '12px' }}>
                <div className="form-grid">
                  <label className="form-field">Trigger mode
                    <select value={triggerMode} onChange={e => setTriggerMode(e.target.value)}>
                      <option value="threshold">New approved image threshold</option>
                      <option value="daily">Scheduled daily window</option>
                      <option value="weekly">Scheduled weekly window</option>
                      <option value="threshold_and_window">Threshold + time window</option>
                      <option value="manual">Manual only</option>
                    </select>
                  </label>
                  <label className="form-field">New image threshold<input type="number" min={1} max={10000} value={threshold} onChange={e => setThreshold(e.target.value)} /></label>
                  <label className="form-field">Check interval (min)<input type="number" min={1} max={1440} value={intervalMins} onChange={e => setIntervalMins(e.target.value)} /></label>
                  <label className="form-field">Min hours between jobs<input type="number" step="0.5" min={0} max={720} value={minHours} onChange={e => setMinHours(e.target.value)} /></label>
                </div>
                <button className="btn" type="submit" disabled={busy}>Save scheduler settings</button>
              </form>
            )}
          </div>
        )}

        {/* 1. Training Readiness */}
        <div className="annotation-form">
          <h3><CheckCircle2 size={16} /> Training readiness</h3>
          {gov ? (
            <div style={{ fontSize: '0.84rem' }}>
              <p>
                <strong>Status:</strong> {gov.training_ready ? 'Ready for training' : 'Not ready'} ·{' '}
                <strong>Eligible training images:</strong> {gov.training_eligible} ·{' '}
                <strong>Validation/Test:</strong> {gov.validation_and_testing} ·{' '}
                <strong>Device:</strong> {readiness?.training_summary?.device || 'cpu'}
              </p>
              {gov.blocking_reasons?.length > 0 && (
                <p className="form-error" style={{ marginTop: '8px' }}>
                  <strong>Blocking reasons:</strong> {gov.blocking_reasons.join('; ')}
                </p>
              )}
            </div>
          ) : <p className="helper-text">Loading readiness…</p>}
        </div>

        {/* 2. Training Configuration */}
        {capabilities.simulate ? (
          <form onSubmit={startTraining} className="annotation-form">
            <h3>Manual training configuration</h3>
            <div className="form-grid">
              <label className="form-field">Dataset snapshot
                <select required value={snapshotId} onChange={e => setSnapshotId(e.target.value)}>
                  <option value="">Select verified snapshot…</option>
                  {snapshots.map(s => (
                    <option key={s.id} value={s.id} disabled={s.invalidated}>
                      {s.version} · {s.disease} (train {s.train_count}, val {s.validation_count}){s.invalidated ? ' [INVALIDATED]' : ''}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">Architecture
                <select value={architecture} onChange={e => setArchitecture(e.target.value)}>
                  {(readiness?.supported_architectures || ['blockmed_spatial_cnn_v2', 'blockmed_tiny_cnn_v1']).map(a => (
                    <option key={a} value={a}>{a}</option>
                  ))}
                </select>
              </label>
              <label className="form-field">Parent model (optional fine-tune)
                <select value={parentModelId} onChange={e => setParentModelId(e.target.value)}>
                  <option value="">Initialize fresh weights</option>
                  {completedCandidates.map(c => (
                    <option key={c.candidate_model_id} value={c.candidate_model_id}>
                      Candidate {c.candidate_model_id.slice(0, 24)}…
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">Epochs<input type="number" min={1} max={50} value={epochs} onChange={e => setEpochs(e.target.value)} /></label>
              <label className="form-field">Batch size<input type="number" min={2} max={128} value={batchSize} onChange={e => setBatchSize(e.target.value)} /></label>
              <label className="form-field">Learning rate<input type="number" step="0.0001" min="0.00001" max="0.1" value={learningRate} onChange={e => setLearningRate(e.target.value)} /></label>
              <label className="form-field">Random seed<input type="number" min={0} value={seed} onChange={e => setSeed(e.target.value)} /></label>
            </div>
            <button className="btn btn-primary" type="submit" disabled={busy || !snapshotId || Boolean(activeJob)}>
              <Play size={15} /> {busy ? 'Starting…' : activeJob ? 'Training in progress…' : 'Start training job'}
            </button>
          </form>
        ) : (
          <p className="permission-note">Researcher or administrator role required to start or cancel training jobs.</p>
        )}

        {/* 3. Live Training Monitoring & Charts */}
        {activeJob && (
          <div className="prediction-card" role="status">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
              <h3>Active job · {activeJob.id.slice(0, 12)}… ({activeJob.status})</h3>
              {capabilities.simulate && (
                <button type="button" className="btn" onClick={() => cancelJob(activeJob.id)}>
                  <Square size={14} /> Cancel training
                </button>
              )}
            </div>
            <p>Epoch {activeJob.current_epoch} / {activeJob.total_epochs} · Elapsed: {activeJob.elapsed_seconds}s · Device: {activeJob.resource_usage?.device}</p>
            <div className="prob-bar-container" aria-hidden="true">
              <div className="prob-bar-fill" style={{ width: `${Math.round((activeJob.current_epoch / Math.max(1, activeJob.total_epochs)) * 100)}%`, background: 'var(--google-blue)' }} />
            </div>
          </div>
        )}

        {chartJob?.history?.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', marginTop: '14px' }}>
            <MetricChart
              title={`Loss curve (${chartJob.snapshot_version})`}
              seriesA={chartJob.history.map(h => h.train_loss)}
              seriesB={chartJob.history.map(h => h.val_loss)}
              labelA="Train loss"
              labelB="Val loss"
            />
            <MetricChart
              title={`Accuracy curve (${chartJob.snapshot_version})`}
              seriesA={chartJob.history.map(h => h.train_accuracy)}
              seriesB={chartJob.history.map(h => h.val_accuracy)}
              labelA="Train acc"
              labelB="Val acc"
            />
          </div>
        )}

        {/* 4. Training History & Scheduler Decisions */}
        <div className="section-header" style={{ paddingLeft: 0, paddingRight: 0 }}>
          <h3>Training history ({jobs.length})</h3>
        </div>
        <div className="table-scroll">
          <table className="google-table">
            <thead>
              <tr><th>Job / Snapshot</th><th>Status</th><th>Epochs</th><th>Best Metrics</th><th>Candidate Model</th></tr>
            </thead>
            <tbody>
              {jobs.map(j => (
                <tr key={j.id}>
                  <td><strong>{j.snapshot_version}</strong><br /><small className="font-mono">{j.id.slice(0, 12)}…</small></td>
                  <td><strong>{j.status}</strong>{j.failure_reason && <><br /><small>{j.failure_reason}</small></>}</td>
                  <td>{j.current_epoch} / {j.total_epochs} ({j.elapsed_seconds}s)</td>
                  <td>{j.metrics ? `Val Loss: ${j.metrics.best_val_loss} · Acc: ${(j.metrics.accuracy * 100).toFixed(1)}%` : '—'}</td>
                  <td className="font-mono">{j.candidate_model_id ? `${j.candidate_model_id.slice(0, 22)}…` : '—'}</td>
                </tr>
              ))}
              {!jobs.length && <tr><td colSpan={5}>No image training jobs executed yet.</td></tr>}
            </tbody>
          </table>
        </div>

        <div className="section-header" style={{ paddingLeft: 0, paddingRight: 0 }}>
          <h3>Scheduler decision log ({schedHistory.length})</h3>
        </div>
        <div className="table-scroll">
          <table className="google-table">
            <thead><tr><th>Timestamp</th><th>Decision</th><th>Reason</th></tr></thead>
            <tbody>
              {schedHistory.map(d => (
                <tr key={d.id}>
                  <td>{d.timestamp}</td>
                  <td><strong>{d.decision}</strong>{d.dry_run ? ' (dry-run)' : ''}</td>
                  <td>{d.reason}</td>
                </tr>
              ))}
              {!schedHistory.length && <tr><td colSpan={3}>No scheduler decisions recorded yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
