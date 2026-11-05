import React from 'react'
import {
  Activity,
  ShieldCheck,
  Network,
  Server,
  Flame,
  ShieldAlert
} from 'lucide-react'

export default function MetricsGrid({ status }) {
  return (
    <section className="metrics-grid" aria-label="System Metrics Overview">
      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Diagnostic Accuracy</span>
          <div className="metric-icon-box metric-icon-blue">
            <Activity size={18} />
          </div>
        </div>
        <div className="metric-value font-mono">
          {status ? `${status.diagnostic_accuracy_percent}%` : '--'}
        </div>
        <div className="metric-sub">
          <span style={{ color: 'var(--google-green)', fontWeight: 600 }}>Target:</span>
          <span>&gt; 80.0% Target Convergence</span>
        </div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Model F1-Score</span>
          <div className="metric-icon-box metric-icon-green">
            <ShieldCheck size={18} />
          </div>
        </div>
        <div className="metric-value font-mono">
          {status ? status.f1_score : '--'}
        </div>
        <div className="metric-sub">Harmonic Mean of Precision & Recall</div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Communication Round</span>
          <div className="metric-icon-box metric-icon-blue">
            <Network size={18} />
          </div>
        </div>
        <div className="metric-value font-mono">
          {status ? `Round #${status.current_round}` : '--'}
        </div>
        <div className="metric-sub">Blockchain Federated Epoch Counter</div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Consortium Centers</span>
          <div className="metric-icon-box metric-icon-purple">
            <Server size={18} />
          </div>
        </div>
        <div className="metric-value font-mono">
          {status ? `${status.active_hospitals} / ${status.total_hospitals}` : '--'}
        </div>
        <div className="metric-sub">
          <span style={{ color: (status?.quarantined_count || 0) > 0 ? 'var(--google-amber)' : 'var(--google-green)', fontWeight: 600 }}>
            {status?.quarantined_count || 0} Quarantined
          </span>
          <span>• Zero-Trust Mesh</span>
        </div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Slashed Stake Pool</span>
          <div className="metric-icon-box metric-icon-red">
            <Flame size={18} />
          </div>
        </div>
        <div className="metric-value font-mono" style={{ color: 'var(--google-red)' }}>
          {status ? `${status.cumulative_slashed_stake_eth} ETH` : '0 ETH'}
        </div>
        <div className="metric-sub">Smart Contract Slashing Penalty Pool</div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span className="metric-label">Active Threat Vector</span>
          <div className="metric-icon-box metric-icon-amber">
            <ShieldAlert size={18} />
          </div>
        </div>
        <div
          className="metric-value font-mono"
          style={{
            fontSize: '1.05rem',
            color: status?.attack_mode?.includes('Honest') ? 'var(--google-green)' : 'var(--google-red)'
          }}
        >
          {status?.attack_mode || 'None (Honest Epoch)'}
        </div>
        <div className="metric-sub">Real-Time Threat Level Status</div>
      </div>
    </section>
  )
}

