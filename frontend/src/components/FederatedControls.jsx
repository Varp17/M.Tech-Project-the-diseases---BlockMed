import React from 'react'
import {
  Play,
  ShieldAlert,
  Clock,
  AlertTriangle,
  CheckCircle2,
  TrendingDown
} from 'lucide-react'

export default function FederatedControls({
  loadingStep,
  busy,
  handleSimStep,
  selectedAttackType,
  setSelectedAttackType,
  status,
  daemonLoading,
  handleToggleDaemon,
  lastEvent,
  activeTab,
  canSimulate,
  canAdminister
}) {
  return (
    <>
      {/* Simulation Controls Bar */}
      <section className="simulation-bar" aria-label="Simulation Controls">
        <div>
          <h2 style={{ fontSize: '0.98rem', fontWeight: 700, color: 'var(--text-primary)' }}>
            Federated Learning Simulation Orchestrator
          </h2>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            Step rounds with honest trust bootstrapping, or select and inject Byzantine poisoning attacks to evaluate autonomous state rollback.
          </p>
          {!canSimulate && <p className="permission-note">Your role can view training telemetry. A researcher or administrator is required to run simulation rounds.</p>}
        </div>

        <div className="sim-actions">
          <button
            id="btn-step-honest"
            className="btn btn-primary"
            disabled={busy || !canSimulate}
            onClick={() => handleSimStep(false)}
            aria-label="Step 1 honest round"
          >
            <Play size={16} />
            <span>{loadingStep ? 'Aggregating...' : 'Step 1 Round (Honest)'}</span>
          </button>

          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <select
              className="attack-select"
              value={selectedAttackType}
              onChange={(e) => setSelectedAttackType(e.target.value)}
              title="Select Byzantine attack vector"
              aria-label="Select Byzantine attack vector"
              disabled={busy || !canSimulate}
            >
              <option value="stealth_evasion">Stealth Evasion Attack (Targeted Noise)</option>
              <option value="sign_flip">Sign-Flip Gradient Poisoning</option>
            </select>

            <button
              id="btn-step-attack"
              className="btn btn-danger"
              disabled={busy || !canSimulate}
              onClick={() => handleSimStep(true)}
              aria-label="Inject Byzantine attack"
            >
              <ShieldAlert size={16} />
              <span>{loadingStep ? 'Injecting Attack...' : 'Inject Attack (3 Centers)'}</span>
            </button>
          </div>

          {canAdminister && <button
            id="btn-toggle-daemon"
            className="btn"
            style={{
              borderColor: status?.daemon?.daemon_active ? 'var(--google-red)' : 'var(--google-green)',
              background: status?.daemon?.daemon_active ? 'var(--google-red-light)' : 'var(--google-green-light)',
              color: status?.daemon?.daemon_active ? 'var(--google-red-text)' : 'var(--google-green-text)'
            }}
            disabled={busy}
            onClick={handleToggleDaemon}
            title="Automated 24/7 continuous federated learning daemon"
            aria-label="Toggle continuous background daemon"
          >
            <Clock size={16} />
            <span>
              {daemonLoading
                ? 'Updating...'
                : status?.daemon?.daemon_active
                ? `24/7 Daemon ACTIVE (Cycle #${status.daemon.total_cycles_completed})`
                : 'Start 24/7 Auto-Train Daemon'}
            </span>
          </button>}
        </div>
      </section>

      {/* Live Feedback Callout */}
      {lastEvent && (
        <div
          className={`status-callout ${
            lastEvent.rollback_executed ? 'callout-rollback' : 'callout-certified'
          }`}
          role="status"
          aria-live="polite"
        >
          {lastEvent.rollback_executed ? (
            <AlertTriangle size={22} color="var(--google-red)" />
          ) : (
            <CheckCircle2 size={22} color="var(--google-green)" />
          )}
          <div style={{ flex: 1 }}>
            <strong>
              {lastEvent.rollback_executed
                ? '⚠️ [AUTONOMOUS STATE ROLLBACK EXECUTED]'
                : '✅ [SIMULATION ROUND ACCEPTED]'}
            </strong>{' '}
            <span>
              {lastEvent.latest_event?.text ||
                `Round ${lastEvent.round_completed} processed successfully.`}
            </span>
          </div>
          {lastEvent.rollback_executed && (
            <span style={{ fontWeight: 700, fontSize: '0.8rem', background: 'var(--google-red)', color: '#fff', padding: '3px 10px', borderRadius: '12px' }}>
              Cumulative penalty: {lastEvent.cumulative_slashed_eth ?? 'Unavailable'} simulated ETH
            </span>
          )}
        </div>
      )}

      {/* Backprop Telemetry */}
      {status?.backprop_telemetry && (activeTab === 'overview' || activeTab === 'federated') && (
        <section className="section-card" aria-label="Backpropagation Telemetry">
          <div className="section-header">
            <div className="section-title">
              <TrendingDown size={18} color="var(--google-green)" />
              <span>Backpropagation Dynamics & Client Gradient Telemetry</span>
            </div>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
              Cross-Entropy Loss • Batch Size: 32 • SGD Optimizer
            </span>
          </div>

          <div className="panel-body">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '14px' }}>
              <div style={{ padding: '14px 16px', background: 'var(--bg-page)', borderRadius: '10px', border: '1px solid var(--border-light)' }}>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', textTransform: 'uppercase', fontWeight: 600 }}>Cross-Entropy Loss</div>
                <div className="font-mono" style={{ fontSize: '1.4rem', fontWeight: 700, color: 'var(--google-blue)', marginTop: '4px' }}>
                  {status.backprop_telemetry.global_loss}
                </div>
                <div style={{ fontSize: '0.74rem', color: 'var(--google-green)', marginTop: '2px', fontWeight: 600 }}>
                  ↓ {status.backprop_telemetry.average_loss_reduction_percent}% loss reduction
                </div>
              </div>

              <div style={{ padding: '14px 16px', background: 'var(--bg-page)', borderRadius: '10px', border: '1px solid var(--border-light)' }}>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', textTransform: 'uppercase', fontWeight: 600 }}>Gradient L2 Norm</div>
                <div className="font-mono" style={{ fontSize: '1.4rem', fontWeight: 700, color: 'var(--google-purple)', marginTop: '4px' }}>
                  {status.backprop_telemetry.average_gradient_l2_norm}
                </div>
                <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', marginTop: '2px' }}>
                  Measured L2 norm of submitted updates
                </div>
              </div>

              <div style={{ padding: '14px 16px', background: 'var(--bg-page)', borderRadius: '10px', border: '1px solid var(--border-light)' }}>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', textTransform: 'uppercase', fontWeight: 600 }}>Total client steps this round</div>
                <div className="font-mono" style={{ fontSize: '1.4rem', fontWeight: 700, color: 'var(--google-amber)', marginTop: '4px' }}>
                  {status.backprop_telemetry.backprop_steps} Steps
                </div>
                <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', marginTop: '2px' }}>
                  Batch size: 32 | Local epochs: 2
                </div>
              </div>

              <div style={{ padding: '14px 16px', background: 'var(--bg-page)', borderRadius: '10px', border: '1px solid var(--border-light)' }}>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', textTransform: 'uppercase', fontWeight: 600 }}>Convergence Stability</div>
                <div className="font-mono" style={{ fontSize: '1.4rem', fontWeight: 700, color: 'var(--text-secondary)', marginTop: '4px' }}>
                  {status.backprop_telemetry.convergence_stability || 'Not measured'}
                </div>
                <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', marginTop: '2px' }}>
                  Validation decisions use synthetic reference data
                </div>
              </div>
            </div>

            {/* Hospital-by-Hospital Backpropagation Breakdown Table */}
            {status.backprop_telemetry.hospital_backprops && status.backprop_telemetry.hospital_backprops.length > 0 && (
              <div style={{ marginTop: '16px' }}>
                <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-primary)', marginBottom: '8px' }}>
                  Participating Center Gradient Telemetry (Round #{status.current_round}):
                </div>
                <table className="google-table">
                  <thead>
                    <tr>
                      <th>Center #</th>
                      <th>Initial Loss</th>
                      <th>Final Loss</th>
                      <th>Reduction %</th>
                      <th>Gradient L2 Norm</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {status.backprop_telemetry.hospital_backprops.map((hb) => (
                      <tr key={hb.hospital_id}>
                        <td style={{ fontWeight: 600 }}>Center {hb.center_number}</td>
                        <td className="font-mono">{hb.loss_initial}</td>
                        <td className="font-mono" style={{ color: 'var(--google-green)', fontWeight: 600 }}>{hb.loss_final}</td>
                        <td className="font-mono" style={{ color: 'var(--google-blue)' }}>↓ {hb.loss_reduction_percent}%</td>
                        <td className="font-mono">{hb.gradient_l2_norm}</td>
                        <td>
                          <span className="badge-tag badge-honest">Trained</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}
    </>
  )
}

