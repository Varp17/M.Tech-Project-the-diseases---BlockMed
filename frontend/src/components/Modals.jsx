import { useEffect, useRef } from 'react'

function Modal({ show, onClose, title, children }) {
  const container = useRef(null)
  const titleId = title.toLowerCase().replace(/[^a-z]+/g, '-')
  useEffect(() => {
    if (!show) return
    const previous = document.activeElement
    const priorOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    container.current?.querySelector('button')?.focus()
    const onKey = event => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); return }
      if (event.key !== 'Tab') return
      const elements = [...(container.current?.querySelectorAll('button, a[href], input, select, textarea, [tabindex="0"]') || [])].filter(element => !element.disabled)
      const first = elements[0], last = elements[elements.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => { document.body.style.overflow = priorOverflow; document.removeEventListener('keydown', onKey); previous?.focus() }
  }, [show, onClose])
  if (!show) return null
  return <div className="modal-overlay" onClick={onClose}><div ref={container} className="modal-content" role="dialog" aria-modal="true" aria-labelledby={titleId} onClick={event => event.stopPropagation()}>
    <div className="section-header"><h2 id={titleId}>{title}</h2><button className="btn" onClick={onClose}>Close</button></div>{children}
  </div></div>
}

function LoadingState({ error, onRetry }) {
  return error ? <div role="alert"><p>{error}</p><button className="btn" onClick={onRetry}>Retry</button></div> : <p role="status">Loading research data…</p>
}

export function LiteratureModal({ show, onClose }) {
  return <Modal show={show} onClose={onClose} title="Research references">
    <p>The repository includes these papers. They are references for the research design; they do not establish clinical validation or production deployment of this prototype.</p>
    <ul>{['2205.11096', '2304.13360', '2307.00543', '2310.13403', '2312.00035'].map(id => <li key={id}><a href={`https://arxiv.org/abs/${id}`} target="_blank" rel="noreferrer">Repository reference: arXiv {id}</a></li>)}</ul>
    <p className="helper-text">See the evaluation and architecture documentation for implemented behavior and remaining validation work.</p>
  </Modal>
}

export function TopologyModal({ show, onClose, topologyData, error, onRetry }) {
  return <Modal show={show} onClose={onClose} title="Research architecture">
    <p>The dashboard represents simulated hospital clients in a local research process. Local account roles protect this workspace. The hospital role and network entries below describe proposed integration; they do not demonstrate deployed mTLS or hospital identity federation.</p>
    {topologyData ? <div className="table-scroll"><table className="google-table"><thead><tr><th>Proposed role</th><th>Proposed authentication</th><th>Proposed capabilities</th></tr></thead><tbody>
      {topologyData.rbac_matrix?.map((role, index) => <tr key={index}><td>{role.role}</td><td>{role.auth}</td><td>{role.permissions?.join(', ')}</td></tr>)}
    </tbody></table></div> : <LoadingState error={error} onRetry={onRetry} />}
  </Modal>
}

export function CrmModal({ show, onClose, crmData, error, onRetry }) {
  return <Modal show={show} onClose={onClose} title="Simulated patient registry">
    <p>These are demonstration records. This prototype does not connect to ABDM or verify real patient consent.</p>
    {crmData ? <div className="table-scroll"><table className="google-table"><thead><tr><th>Demo identifier</th><th>Center</th><th>Demonstration cohort</th><th>Simulated consent status</th></tr></thead><tbody>
      {crmData.patients?.map(patient => <tr key={patient.patient_id}><td>{patient.patient_id}</td><td>{patient.registered_hospital}</td><td>{patient.primary_diagnosis}</td><td>{patient.consent_artifact?.status}</td></tr>)}
    </tbody></table></div> : <LoadingState error={error} onRetry={onRetry} />}
  </Modal>
}
