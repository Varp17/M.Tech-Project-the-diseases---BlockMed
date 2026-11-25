import { Activity, ShieldCheck, Network, Server, Flame, ShieldAlert } from 'lucide-react'

export default function MetricsGrid({ status }) {
  const number = value => typeof value === 'number' && Number.isFinite(value) ? Number(value.toFixed(3)) : '—'
  const cards = [
    [Activity, 'Synthetic test accuracy', status ? `${number(status.diagnostic_accuracy_percent)}%` : '—', `${status?.evaluation_samples ?? '—'} held-out synthetic samples`],
    [ShieldCheck, 'Synthetic test F1', number(status?.f1_score), `Precision: ${number(status?.precision)} · Recall: ${number(status?.recall)}`],
    [Network, 'Communication round', status ? `#${status.current_round}` : '—', 'Local federated simulation'],
    [Server, 'Simulated centers', status ? `${status.active_hospitals} / ${status.total_hospitals}` : '—', `${status?.quarantined_count ?? '—'} quarantined in simulation`],
    [Flame, 'Simulated penalty pool', status ? `${status.cumulative_slashed_stake_eth} ETH` : '—', 'No real funds or blockchain transactions'],
    [ShieldAlert, 'Injected attack mode', status?.attack_mode || '—', 'Controlled research experiment']
  ]
  return <section className="metrics-grid" aria-label="Synthetic experiment metrics">{cards.map(([Icon, label, value, detail]) =>
    <div className="metric-card" key={label}><div className="metric-top"><span className="metric-label">{label}</span><div className="metric-icon-box metric-icon-blue"><Icon size={18} /></div></div><div className="metric-value font-mono">{value}</div><div className="metric-sub">{detail}</div></div>
  )}</section>
}
