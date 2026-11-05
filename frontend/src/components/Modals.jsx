import React from 'react'
import { BookOpen, Network, Database } from 'lucide-react'

export function LiteratureModal({ show, onClose, papersData }) {
  if (!show) return null
  return (
    <div className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label="Literature Gap Matrix">
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <BookOpen size={22} color="var(--google-blue)" />
            <h2 style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--text-primary)' }}>
              Thesis Literature Gap Matrix & Paper Analysis
            </h2>
          </div>
          <button className="btn" onClick={onClose} aria-label="Close modal">
            Close
          </button>
        </div>

        <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
          Comparative breakdown of the base research papers in your repository, contrasting their limitations with our proposed Self-Healing Blockchain Rollback contribution.
        </p>

        <table className="google-table">
          <thead>
            <tr>
              <th>Paper & Citation</th>
              <th>Key Technical Mechanism</th>
              <th>Critical Gap / Limitation</th>
              <th>Our Solution (Novelty)</th>
            </tr>
          </thead>
          <tbody>
            {papersData.map((p) => (
              <tr key={p.id}>
                <td>
                  <strong style={{ color: 'var(--google-blue)' }}>{p.id}</strong>
                  <br />
                  <span style={{ color: 'var(--text-tertiary)', fontSize: '0.72rem' }}>
                    {p.authors}
                  </span>
                </td>
                <td>{p.title}</td>
                <td style={{ color: 'var(--google-red)', fontWeight: 500 }}>{p.gap}</td>
                <td style={{ color: 'var(--google-green)', fontWeight: 600 }}>{p.solution}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function TopologyModal({ show, onClose, topologyData }) {
  if (!show) return null
  return (
    <div className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label="Consortium Mesh and RBAC Matrix">
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Network size={22} color="var(--google-blue)" />
            <h2 style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--text-primary)' }}>
              Interconnected Hospital Consortium Mesh & RBAC Matrix
            </h2>
          </div>
          <button className="btn" onClick={onClose} aria-label="Close modal">
            Close
          </button>
        </div>

        <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
          Zero-Trust architectural mesh connecting 10 Indian tertiary hospital nodes via mutual TLS 1.3 tunnels, ECDSA secp256k1 signed gradient exchange, and server-side RBAC authorization.
        </p>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '12px', marginTop: '10px', marginBottom: '14px' }}>
          <div style={{ padding: '12px 14px', background: 'var(--google-blue-light)', borderRadius: '8px', border: '1px solid rgba(26, 115, 232, 0.2)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--google-blue-text)', fontWeight: 700 }}>COMMUNICATION SECURITY</div>
            <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '2px' }}>mTLS 1.3 / X.509 RSA-2048</div>
          </div>
          <div style={{ padding: '12px 14px', background: 'var(--google-green-light)', borderRadius: '8px', border: '1px solid rgba(30, 142, 62, 0.2)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--google-green-text)', fontWeight: 700 }}>CONSENSUS ALGORITHM</div>
            <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '2px' }}>FLTrust + Committee Rollback</div>
          </div>
          <div style={{ padding: '12px 14px', background: 'var(--google-purple-light)', borderRadius: '8px', border: '1px solid rgba(132, 48, 206, 0.2)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--google-purple-text)', fontWeight: 700 }}>IDENTITY FEDERATION</div>
            <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '2px' }}>ABDM / ABHA Healthcare ID</div>
          </div>
        </div>

        <h3 style={{ fontSize: '0.92rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '16px', marginBottom: '6px' }}>
          Role-Based Access Control (RBAC) Security Matrix
        </h3>
        {topologyData?.rbac_matrix && (
          <table className="google-table">
            <thead>
              <tr>
                <th>Clinical Role</th>
                <th>Authentication Method</th>
                <th>Authorized Privileges & Capabilities</th>
              </tr>
            </thead>
            <tbody>
              {topologyData.rbac_matrix.map((r, rIdx) => (
                <tr key={rIdx}>
                  <td style={{ fontWeight: 700, color: 'var(--google-blue)' }}>{r.role}</td>
                  <td className="font-mono" style={{ fontSize: '0.74rem' }}>{r.auth}</td>
                  <td>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                      {r.permissions.map((p, pIdx) => (
                        <span key={pIdx} className="badge-tag" style={{ background: 'var(--bg-page)', border: '1px solid var(--border-light)', color: 'var(--text-primary)' }}>
                          {p}
                        </span>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

export function CrmModal({ show, onClose, crmData }) {
  if (!show) return null
  return (
    <div className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label="Patient CRM and ABHA Consent Registry">
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Database size={22} color="var(--google-blue)" />
            <h2 style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--text-primary)' }}>
              Longitudinal Patient CRM & ABDM Consent Artifact Registry
            </h2>
          </div>
          <button className="btn" onClick={onClose} aria-label="Close modal">
            Close
          </button>
        </div>

        <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
          Compliant with India's Ayushman Bharat Digital Mission (ABDM). Features zero-trust anonymization, revocable patient consent artifacts, and longitudinal cancer registry tracking across all 10 consortium hospital centers.
        </p>

        {crmData ? (
          <table className="google-table">
            <thead>
              <tr>
                <th>ABHA Patient ID</th>
                <th>Age / Gender</th>
                <th>Registered Center</th>
                <th>Diagnosis Cohort</th>
                <th>Consent Artifact ID</th>
                <th>Consent Status</th>
                <th>Encrypted EMR</th>
              </tr>
            </thead>
            <tbody>
              {crmData.patients?.map((pt) => (
                <tr key={pt.patient_id}>
                  <td className="font-mono" style={{ fontWeight: 700, color: 'var(--google-blue)' }}>
                    {pt.abha_id}
                  </td>
                  <td>{pt.age}y / {pt.gender}</td>
                  <td>{pt.registered_hospital}</td>
                  <td>
                    <span className="badge-tag" style={{ background: 'var(--google-blue-light)', color: 'var(--google-blue-text)' }}>
                      {pt.primary_diagnosis}
                    </span>
                  </td>
                  <td className="font-mono" style={{ fontSize: '0.72rem' }}>
                    {pt.consent_artifact?.consent_id}
                  </td>
                  <td>
                    <span className="badge-tag badge-honest">
                      {pt.consent_artifact?.status}
                    </span>
                  </td>
                  <td className="font-mono" style={{ fontSize: '0.72rem', color: 'var(--text-tertiary)' }}>
                    {pt.encrypted_record_hash}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>Loading patient CRM data...</p>
        )}
      </div>
    </div>
  )
}

