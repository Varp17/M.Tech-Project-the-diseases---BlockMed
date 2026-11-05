import React from 'react'
import { Network, Search } from 'lucide-react'

export default function HospitalGrid({
  filteredHospitals,
  hospitalFilter,
  setHospitalFilter,
  searchQuery,
  setSearchQuery,
  attackActive
}) {
  return (
    <div className="section-card">
      <div className="section-header">
        <div className="section-title">
          <Network size={18} color="var(--google-blue)" />
          <span>Consortium Hospital Nodes ({filteredHospitals.length} of 10 Displayed)</span>
        </div>
        {/* Hospital Status Filter Chips */}
        <div style={{ display: 'flex', gap: '4px' }}>
          <button
            onClick={() => setHospitalFilter('all')}
            className={`preset-chip ${hospitalFilter === 'all' ? 'active' : ''}`}
            style={{ fontSize: '0.7rem', padding: '3px 8px' }}
            aria-label="Filter all hospitals"
          >
            All
          </button>
          <button
            onClick={() => setHospitalFilter('honest')}
            className={`preset-chip ${hospitalFilter === 'honest' ? 'active' : ''}`}
            style={{ fontSize: '0.7rem', padding: '3px 8px' }}
            aria-label="Filter honest hospitals"
          >
            Honest
          </button>
          <button
            onClick={() => setHospitalFilter('quarantined')}
            className={`preset-chip ${hospitalFilter === 'quarantined' ? 'active' : ''}`}
            style={{ fontSize: '0.7rem', padding: '3px 8px' }}
            aria-label="Filter quarantined hospitals"
          >
            Quarantined
          </button>
          <button
            onClick={() => setHospitalFilter('compromised')}
            className={`preset-chip ${hospitalFilter === 'compromised' ? 'active' : ''}`}
            style={{ fontSize: '0.7rem', padding: '3px 8px' }}
            aria-label="Filter compromised hospitals"
          >
            Compromised
          </button>
        </div>
      </div>

      <div className="panel-body">
        {filteredHospitals.length === 0 ? (
          <div style={{
            padding: '32px 20px',
            textAlign: 'center',
            color: 'var(--text-secondary)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: '8px'
          }}>
            <Search size={32} style={{ opacity: 0.4 }} />
            <div style={{ fontWeight: 600, fontSize: '0.92rem', color: 'var(--text-primary)' }}>
              No Consortium Centers Match Filter
            </div>
            <div style={{ fontSize: '0.78rem' }}>
              No hospital nodes found matching "{hospitalFilter}" with query "{searchQuery}".
            </div>
            <button
              onClick={() => { setHospitalFilter('all'); setSearchQuery(''); }}
              className="btn"
              style={{ marginTop: '8px', padding: '4px 14px', fontSize: '0.76rem' }}
            >
              Reset Filter
            </button>
          </div>
        ) : (
          <div className="hospitals-grid">
            {filteredHospitals.map((h) => {
              let cardClass = 'hospital-card'
              let badge = <span className="badge-tag badge-honest">Honest</span>
              if (h.is_quarantined) {
                cardClass += ' quarantined'
                badge = <span className="badge-tag badge-quar">Quarantined</span>
              } else if (h.is_byzantine && attackActive) {
                cardClass += ' byzantine'
                badge = <span className="badge-tag badge-byz">Compromised</span>
              } else {
                cardClass += ' honest'
              }

              return (
                <div key={h.id} className={cardClass}>
                  <div className="hospital-top">
                    <div>
                      <div className="hospital-name">
                        #{h.center_number} {h.name}
                      </div>
                      <div className="hospital-scanner">{h.scanner}</div>
                    </div>
                    {badge}
                  </div>

                  <div className="hospital-meta">
                    <span>Role: {h.role}</span>
                    <span className="font-mono" style={{ fontWeight: 600, color: h.is_quarantined ? 'var(--google-amber-text)' : 'var(--google-blue)' }}>
                      {h.staked_eth} ETH Staked
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

