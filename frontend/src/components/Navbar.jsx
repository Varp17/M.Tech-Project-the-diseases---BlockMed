import React from 'react'
import {
  BrainCircuit,
  Search,
  BookOpen,
  Network,
  Database,
  Download,
  RotateCcw,
  LogOut
} from 'lucide-react'

export default function Navbar({
  searchQuery,
  setSearchQuery,
  backendConnected,
  onOpenPapers,
  onOpenTopology,
  onOpenCrm,
  onExportAudit,
  onResetSim,
  busy,
  session,
  capabilities,
  onLogout
}) {
  return (
    <header className="app-header">
      <div className="brand-wrapper">
        <div className="brand-logo-icon">
          <BrainCircuit size={24} />
        </div>
        <div className="brand-headings">
          <h1>
            <span>BlockMed</span>
            <span style={{ fontWeight: 400, color: 'var(--text-tertiary)' }}>|</span>
            <span style={{ color: 'var(--google-blue)' }}>Federated Learning Lab</span>
            <span className="brand-badge">Research</span>
          </h1>
          <p>Synthetic experiments • Local checkpoints • Dataset annotation review</p>
        </div>
      </div>

      {/* Global Real-Time Search Bar */}
      <div className="search-filter-bar">
        <Search size={16} color="var(--text-tertiary)" />
        <input
          type="text"
          id="global-search-input"
          placeholder="Search simulated centers or synthetic samples…"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          aria-label="Search hospitals, scanners, or cases"
        />
        {searchQuery && (
          <button
            onClick={() => setSearchQuery('')}
            aria-label="Clear search query"
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-tertiary)', fontSize: '0.8rem' }}
          >
            ✕
          </button>
        )}
      </div>

      {/* Header Actions */}
      <div className="header-controls">
        <div
          className={`badge-live ${backendConnected ? 'connected' : 'disconnected'}`}
          style={{
            borderColor: backendConnected ? 'var(--google-green)' : 'var(--google-red)',
            background: backendConnected ? 'rgba(52, 168, 83, 0.12)' : 'rgba(234, 67, 53, 0.12)',
            color: backendConnected ? 'var(--google-green)' : 'var(--google-red)'
          }}
        >
          <span
            className={`dot-indicator ${backendConnected ? 'animate-pulse-glow' : ''}`}
            style={{ background: backendConnected ? 'var(--google-green)' : 'var(--google-red)' }}
          ></span>
          <span>{backendConnected === null ? 'CONNECTING…' : backendConnected ? 'RESEARCH SERVER CONNECTED' : 'API UNAVAILABLE · RETRYING'}</span>
        </div>

        <button
          id="btn-papers-modal"
          className="btn"
          onClick={onOpenPapers}
          title="Open repository research references"
          aria-label="Open research references"
        >
          <BookOpen size={15} color="var(--google-blue)" />
          <span>References</span>
        </button>

        <button
          id="btn-topology-modal"
          className="btn"
          onClick={onOpenTopology}
          title="View proposed research architecture"
          aria-label="Open research architecture"
        >
          <Network size={15} color="var(--google-blue)" />
          <span>Architecture</span>
        </button>

        <button
          id="btn-crm-modal"
          className="btn"
          onClick={onOpenCrm}
          title="View simulated patient records"
          aria-label="Open simulated patient registry"
        >
          <Database size={15} color="var(--google-blue)" />
          <span>Demo registry</span>
        </button>

        {capabilities.export && <button
          id="btn-audit-export"
          className="btn"
          onClick={onExportAudit}
          disabled={busy}
          title="Export local research audit state"
          aria-label="Export research audit"
        >
          <Download size={15} color="var(--google-blue)" />
          <span>Export audit</span>
        </button>}

        {capabilities.administer && <button
          id="btn-reset-sim"
          className="btn"
          onClick={onResetSim}
          disabled={busy || backendConnected !== true}
          title="Reset synthetic simulation"
          aria-label="Reset research simulation"
        >
          <RotateCcw size={15} color="var(--google-red)" />
          <span>Reset</span>
        </button>}
        <div className="session-badge"><strong>{session.user?.username}</strong><span>{session.user?.role}</span>{!session.auth_enabled && <small>Authentication disabled</small>}</div>
        {session.auth_enabled && <button className="btn" onClick={onLogout}><LogOut size={15} />Sign out</button>}
      </div>
    </header>
  )
}

