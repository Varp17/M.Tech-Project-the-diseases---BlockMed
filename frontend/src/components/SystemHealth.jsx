import { healthRows } from '../health'

const LIFECYCLE_STEPS = ['Contribute', 'Review', 'Train', 'Evaluate', 'Approve', 'Activate', 'Monitor']

export default function SystemHealth({ status, connected, updated, refresh }) {
  const downloadDiagnostics = () => {
    const safeReport = {
      exported_at: new Date().toISOString(),
      connected: Boolean(connected),
      mode: status?.mode ?? null,
      clinical_use_validated: false,
      model_round: status?.model_round ?? null,
      checkpoint_recovery_errors: status?.checkpoint_recovery_errors ?? null,
      blockchain_connected: status?.blockchain_connected ?? false,
      image_model: status?.image_model ? {
        configured: status.image_model.configured,
        available: status.image_model.available,
        status: status.image_model.status,
        disease: status.image_model.disease,
        model_id: status.image_model.model_id,
        generation: status.image_model.generation,
      } : null,
      evaluation_engine: status?.evaluation_engine ?? null,
      model_activation: status?.model_activation ?? null,
      scheduler_state: status?.scheduler?.scheduler_state ?? null,
      scheduler_enabled: status?.scheduler?.enabled ?? null,
      heartbeat_stale: status?.scheduler?.heartbeat_stale ?? null,
      dataset_readiness: status?.image_intake ? {
        training_ready: status.image_intake.training_ready,
        total: status.image_intake.total,
        pending_review: status.image_intake.pending_review,
        approved: status.image_intake.approved,
        integrity_failures: status.image_intake.integrity_failures,
        blocking_reasons: status.image_intake.blocking_reasons,
      } : null,
    }
    const blob = new Blob([JSON.stringify(safeReport, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `blockmed-diagnostics-${new Date().toISOString().slice(0, 10)}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return <section className="section-card">
    <div className="section-header">
      <h2>System health</h2>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className="btn" type="button" onClick={downloadDiagnostics} disabled={!status}>Export diagnostics</button>
        <button className="btn" type="button" onClick={refresh}>Refresh now</button>
      </div>
    </div>
    <div className="panel-body">
      <div role="region" aria-label="Research lifecycle workflow" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', marginBottom: 12, fontSize: 12 }}>
        {LIFECYCLE_STEPS.map((step, i) => (
          <span key={step} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ padding: '2px 8px', borderRadius: 999, background: 'var(--surface-muted, #eef2ff)', fontWeight: 600 }}>{step}</span>
            {i < LIFECYCLE_STEPS.length - 1 && <span aria-hidden="true">→</span>}
          </span>
        ))}
      </div>
      <p className="helper-text">{updated ? `Last successful check · ${updated.toLocaleTimeString()}` : 'Waiting for the first check'}</p>
      {healthRows(status, connected).map(([name, state, detail]) =>
        <div key={name} style={{ padding: '12px 0', borderBottom: '1px solid var(--border-color, #8884)', overflowWrap: 'anywhere' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
            <strong>{name}</strong><span>{state}</span>
          </div>
          <p className="helper-text">{detail}</p>
        </div>
      )}
      <p>Open Integrations to check the optional read-only FHIR connection. Registry decisions do not control model promotion.</p>
    </div>
  </section>
}
