import React from 'react'
import {
  BrainCircuit,
  Search,
  BookOpen,
  Network,
  Database,
  Download,
  RotateCcw
} from 'lucide-react'

export default function Navbar({
  searchQuery,
  setSearchQuery,
  backendConnected,
  onOpenPapers,
  onOpenTopology,
  onOpenCrm,
  onExportAudit,
  onResetSim
}) {
  return (
    <header className="app-header">
      <div className="brand-wrapper">
        <div className="brand-logo-icon">
          <BrainCircuit size={24} />
        </div>
        <div className="brand-headings">
          <h1>
            <span>Google Health</span>
            <span style={{ fontWeight: 400, color: 'var(--text-tertiary)' }}>|</span>
            <span style={{ color: 'var(--google-blue)' }}>Federated Oncology Grid</span>
            <span className="brand-badge">M.Tech Thesis</span>
          </h1>
          <p>Decentralized Multi-Hospital Learning • Blockchain Consensus • Autonomous Rollback Defense</p>
        </div>
      </div>

      {/* Global Real-Time Search Bar */}
      <div className="search-filter-bar">
        <Search size={16} color="var(--text-tertiary)" />
        <input
          type="text"
          id="global-search-input"
          placeholder="Search hospitals, scanners, modalities, or patient cases..."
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
          <span>{backendConnected ? 'SYSTEM LIVE • PORT 8000' : 'API DISCONNECTED (RETRYING)'}</span>
        </div>

        <button
          id="btn-papers-modal"
          className="btn"
          onClick={onOpenPapers}
          title="View comparative analysis of verified base papers"
          aria-label="Open literature gap matrix"
        >
          <BookOpen size={15} color="var(--google-blue)" />
          <span>Literature Gap Matrix</span>
        </button>

        <button
          id="btn-topology-modal"
          className="btn"
          onClick={onOpenTopology}
          title="View interconnected hospital mTLS mesh and RBAC matrix"
          aria-label="Open consortium mesh and RBAC topology"
        >
          <Network size={15} color="var(--google-blue)" />
          <span>Consortium Mesh & RBAC</span>
        </button>

        <button
          id="btn-crm-modal"
          className="btn"
          onClick={onOpenCrm}
          title="View longitudinal patient CRM and ABDM electronic consent artifacts"
          aria-label="Open patient CRM and ABHA registry"
        >
          <Database size={15} color="var(--google-blue)" />
          <span>Patient CRM & ABHA</span>
        </button>

        <button
          id="btn-audit-export"
          className="btn"
          onClick={onExportAudit}
          title="Export full cryptographic ledger for thesis defense"
          aria-label="Export cryptographic audit dossier"
        >
          <Download size={15} color="var(--google-blue)" />
          <span>Export Audit Dossier</span>
        </button>

        <button
          id="btn-reset-sim"
          className="btn"
          onClick={onResetSim}
          title="Reset platform to Round 1 Genesis state"
          aria-label="Reset federated learning platform"
        >
          <RotateCcw size={15} color="var(--google-red)" />
          <span>Reset</span>
        </button>
      </div>
    </header>
  )
}

