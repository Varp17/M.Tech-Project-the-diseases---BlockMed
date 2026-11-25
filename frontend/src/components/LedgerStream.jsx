import React from 'react'
import { Database, ChevronRight } from 'lucide-react'

export default function LedgerStream({ events, latestHash }) {
  return (
    <div className="section-card">
      <div className="section-header">
        <div className="section-title">
          <Database size={18} color="var(--google-purple)" />
          <span>Local simulation event log</span>
        </div>
        <span className="font-mono" style={{ fontSize: '0.74rem', color: 'var(--google-blue)', fontWeight: 600 }}>
          Latest Hash: {latestHash || '--'}
        </span>
      </div>

      <div className="panel-body">
        <p className="helper-text">Local checkpoint hashes record simulation activity. No external blockchain connection is configured.</p>
        <div className="ledger-list font-mono" tabIndex={0} aria-label="Research simulation event log">
          {events?.map((ev, idx) => (
            <div key={idx} className={`ledger-item ${ev.type}`}>
              <ChevronRight size={16} color="var(--google-blue)" />
              <div>
                <span style={{ color: 'var(--text-tertiary)', marginRight: '8px', fontWeight: 600 }}>
                  [R#{ev.round}]
                </span>
                <span style={{ color: 'var(--text-primary)' }}>{ev.text}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

