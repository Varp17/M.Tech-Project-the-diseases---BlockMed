import { useState, useEffect, useCallback, useRef } from 'react'
import { Activity, ShieldAlert, BrainCircuit, Sparkles, Network, BookOpen, AlertTriangle, ClipboardCheck } from 'lucide-react'
import './App.css'
import { createLatestRequest, IMAGE_DISEASES, imageRequestContext, isStalePrediction, jsonPost, requestJson, roleCapabilities } from './api'
import AuthGate from './components/AuthGate'
import UserAdmin from './components/UserAdmin'
import IntegrationsPanel from './components/IntegrationsPanel'
import AccountSecurity from './components/AccountSecurity'
import Navbar from './components/Navbar'
import MetricsGrid from './components/MetricsGrid'
import HospitalGrid from './components/HospitalGrid'
import LedgerStream from './components/LedgerStream'
import InferenceCopilot from './components/InferenceCopilot'
import FederatedControls from './components/FederatedControls'
import PhenotypesView from './components/PhenotypesView'
import AnnotationReview from './components/AnnotationReview'
import { LiteratureModal, TopologyModal, CrmModal } from './components/Modals'

export default function App() {
  return <AuthGate>{({ session, onLogout, onSessionChange }) => <ResearchWorkspace key={session.user?.id || 'local-development'} session={session} onLogout={onLogout} onSessionChange={onSessionChange} />}</AuthGate>
}

function ResearchWorkspace({ session, onLogout, onSessionChange }) {
  const capabilities = roleCapabilities(session)
  const [status, setStatus] = useState(null)
  const [hospitals, setHospitals] = useState([])
  const [samples, setSamples] = useState([])
  const [selectedSample, setSelectedSample] = useState(null)
  const [prediction, setPrediction] = useState(null)
  const [loadingPredict, setLoadingPredict] = useState(false)
  const [lastEvent, setLastEvent] = useState(null)
  const [errorMsg, setErrorMsg] = useState(null)
  const [unsupervised, setUnsupervised] = useState(null)
  const [inferenceMode, setInferenceMode] = useState('preset')
  const [uploadedFile, setUploadedFile] = useState(null)
  const [uploadPreview, setUploadPreview] = useState(null)
  const [uploadModality, setUploadModality] = useState('oncology')
  const [uploadDisease, setUploadDisease] = useState('breast_cancer')
  const [diseases, setDiseases] = useState([])
  const [selectedDiseaseFilter, setSelectedDiseaseFilter] = useState('all')
  const [activeTab, setActiveTab] = useState('overview')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedAttackType, setSelectedAttackType] = useState('stealth_evasion')
  const [hospitalFilter, setHospitalFilter] = useState('all')
  const [backendConnected, setBackendConnected] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null)
  const [activeAction, setActiveAction] = useState(null)
  const actionLock = useRef(false)
  const [predictionRequests] = useState(createLatestRequest)
  const [telemetryRequests] = useState(createLatestRequest)
  const [catalogRequests] = useState(createLatestRequest)
  const [modalRequests] = useState(createLatestRequest)
  const [modal, setModal] = useState(null)
  const [modalData, setModalData] = useState(null)
  const [modalError, setModalError] = useState(null)

  const refreshTelemetry = useCallback(async () => {
    const result = await telemetryRequests.run(async signal => {
      const [nextStatus, nextHospitals] = await Promise.all([
        requestJson('/api/status', { signal }), requestJson('/api/hospitals', { signal })
      ])
      return { nextStatus, nextHospitals }
    })
    if (!result) return
    if (result.error) { setBackendConnected(false); return }
    setStatus(result.data.nextStatus)
    setHospitals(result.data.nextHospitals.hospitals || [])
    setBackendConnected(true)
    setLastUpdated(new Date())
  }, [telemetryRequests])

  const loadCatalog = useCallback(async () => {
    const result = await catalogRequests.run(async signal => Promise.allSettled([
      requestJson('/api/samples', { signal }), requestJson('/api/diseases', { signal }),
      requestJson('/api/unsupervised/clusters', { signal })
    ]))
    if (!result) return
    if (result.error) { setErrorMsg(result.error.message); return }
    const [sampleData, diseaseData, clusterData] = result.data
    if (sampleData.status === 'fulfilled') {
      const nextSamples = sampleData.value.samples || []
      setSamples(nextSamples)
      setSelectedSample(previous => previous || nextSamples[0] || null)
    }
    if (diseaseData.status === 'fulfilled') setDiseases(diseaseData.value.disease_list || [])
    if (clusterData.status === 'fulfilled') setUnsupervised(clusterData.value)
    const failures = result.data.filter(response => response.status === 'rejected')
    if (failures.length) setErrorMsg(`Some research data could not be loaded: ${failures[0].reason.message}`)
  }, [catalogRequests])

  useEffect(() => {
    let stopped = false
    let timer
    const poll = async () => {
      await refreshTelemetry()
      if (!stopped) timer = setTimeout(poll, 4000)
    }
    const initial = setTimeout(() => { poll(); loadCatalog() }, 0)
    return () => {
      stopped = true
      clearTimeout(initial)
      clearTimeout(timer)
      telemetryRequests.cancel()
      catalogRequests.cancel()
      predictionRequests.cancel()
      modalRequests.cancel()
    }
  }, [refreshTelemetry, loadCatalog, telemetryRequests, catalogRequests, predictionRequests, modalRequests])

  useEffect(() => () => { if (uploadPreview) URL.revokeObjectURL(uploadPreview) }, [uploadPreview])

  const invalidatePrediction = () => {
    predictionRequests.cancel()
    setPrediction(null)
    setLoadingPredict(false)
    setErrorMsg(null)
  }
  const changeMode = value => { invalidatePrediction(); setInferenceMode(value) }
  const changeDisease = value => {
    invalidatePrediction()
    setSelectedDiseaseFilter(value)
    setSelectedSample(samples.find(sample => value === 'all' || sample.disease === value) || null)
  }
  const changeModality = value => { invalidatePrediction(); setUploadModality(value); setUploadDisease(IMAGE_DISEASES[value]?.[0] || '') }
  const changeUploadDisease = value => { invalidatePrediction(); setUploadDisease(value) }
  const handleFileChange = event => {
    invalidatePrediction()
    const file = event.target.files?.[0]
    setUploadedFile(null)
    setUploadPreview(null)
    if (!file) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      setErrorMsg('Choose a JPEG, PNG, or WebP image.'); event.target.value = ''; return
    }
    if (file.size === 0 || file.size > 10 * 1024 * 1024) {
      setErrorMsg('Choose a nonempty image of at most 10 MiB.'); event.target.value = ''; return
    }
    setUploadedFile(file)
    setUploadPreview(URL.createObjectURL(file))
  }

  const handlePredict = async sample => {
    if (!capabilities.predict) { setErrorMsg('Your viewer role allows reading the workspace. A researcher or reviewer account is required to run a prediction.'); return }
    const target = sample || selectedSample
    if (!target) return
    invalidatePrediction()
    setSelectedSample(target)
    setLoadingPredict(true)
    const result = await predictionRequests.run(signal => requestJson('/api/predict', {
      ...jsonPost({ features: target.features, modality: target.modality || 'oncology', disease: target.disease }), signal
    }))
    if (!result) return
    setLoadingPredict(false)
    if (result.error) { setErrorMsg(result.error.message); return }
    setPrediction({ ...result.data, input_label: target.label, input_id: target.id })
  }

  const handlePredictImage = async () => {
    if (!capabilities.predict) { setErrorMsg('A researcher or reviewer account is required to inspect an image.'); return }
    if (!uploadedFile) return
    let context
    try { context = imageRequestContext(uploadModality, uploadDisease) }
    catch (error) { setErrorMsg(error.message); return }
    invalidatePrediction()
    setLoadingPredict(true)
    const formData = new FormData()
    formData.append('file', uploadedFile)
    formData.append('modality', context.modality)
    formData.append('disease', context.disease)
    // Upload context is independent of the synthetic sample filter.
    const result = await predictionRequests.run(signal => requestJson('/api/predict-image', {
      method: 'POST', body: formData, signal
    }))
    if (!result) return
    setLoadingPredict(false)
    if (result.error) { setErrorMsg(result.error.message); return }
    setPrediction({ ...result.data, input_label: uploadedFile.name })
  }

  const runAction = async (name, task) => {
    if (actionLock.current) return
    actionLock.current = true
    setActiveAction(name)
    setErrorMsg(null)
    try { await task() } catch (error) { setErrorMsg(error.message) }
    finally { actionLock.current = false; setActiveAction(null) }
  }
  const handleSimStep = injectAttack => runAction('step', async () => {
    invalidatePrediction()
    const data = await requestJson('/api/simulate-step', {
      ...jsonPost({ inject_attack: injectAttack, attack_type: selectedAttackType }), timeoutMs: 90000
    })
    setLastEvent(data)
    await refreshTelemetry()
  })
  const handleToggleDaemon = () => runAction('daemon', async () => {
    await requestJson(status?.daemon?.daemon_active ? '/api/daemon/stop' : '/api/daemon/start', jsonPost({ interval_seconds: 1800 }))
    await refreshTelemetry()
  })
  const handleReset = () => {
    if (!window.confirm('Reset synthetic training state and its simulated event history? Saved annotations are retained.')) return
    runAction('reset', async () => {
      invalidatePrediction()
      await requestJson('/api/reset', { method: 'POST' })
      setLastEvent(null)
      await refreshTelemetry()
      await loadCatalog()
    })
  }
  const handleExportAudit = () => runAction('export', async () => {
    const data = await requestJson('/api/audit-export')
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `BlockMed_Research_Audit_Round_${status?.current_round || 0}.json`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  })
  const closeModal = useCallback(() => { modalRequests.cancel(); setModal(null) }, [modalRequests])
  const openModal = async name => {
    modalRequests.cancel()
    setModal(name)
    setModalData(null)
    setModalError(null)
    if (name === 'papers') return
    const result = await modalRequests.run(signal => requestJson(name === 'topology' ? '/api/network/topology' : '/api/crm/patients', { signal }))
    if (!result) return
    if (result.error) setModalError(result.error.message)
    else setModalData(result.data)
  }

  const q = searchQuery.toLowerCase().trim()
  const filteredHospitals = hospitals.filter(hospital => {
    const matchesSearch = !q || [hospital.name, hospital.scanner, hospital.role, `center ${hospital.center_number}`].some(value => String(value || '').toLowerCase().includes(q))
    const matchesFilter = hospitalFilter === 'all' || (hospitalFilter === 'honest' && !hospital.is_quarantined && !hospital.is_byzantine) ||
      (hospitalFilter === 'quarantined' && hospital.is_quarantined) || (hospitalFilter === 'compromised' && hospital.is_byzantine)
    return matchesSearch && matchesFilter
  })
  const filteredSamples = samples.filter(sample => (selectedDiseaseFilter === 'all' || sample.disease === selectedDiseaseFilter) &&
    (!q || [sample.label, sample.description, sample.modality].some(value => String(value || '').toLowerCase().includes(q))))
  const stalePrediction = isStalePrediction(prediction, status)

  return (
    <div className="app-container">
      <Navbar searchQuery={searchQuery} setSearchQuery={setSearchQuery} backendConnected={backendConnected}
        onOpenPapers={() => openModal('papers')} onOpenTopology={() => openModal('topology')}
        onOpenCrm={() => openModal('crm')} onExportAudit={handleExportAudit} onResetSim={handleReset} busy={Boolean(activeAction)}
        session={session} capabilities={capabilities} onLogout={onLogout} />
      <div className="research-notice" role="note">
        <strong>Research simulation</strong>
        <span>Training data, centers, and penalties are simulated. Clinical use and image diagnosis are unvalidated. Annotations are saved locally for a future independently evaluated dataset.</span>
        <small>{lastUpdated ? `Telemetry updated ${lastUpdated.toLocaleTimeString()}${backendConnected === false ? ' · stale' : ''}` : 'Connecting to the research server…'}</small>
      </div>
      <nav className="google-tab-nav" aria-label="Research sections">
        {[
          ['overview', Activity, 'Overview'], ['inference', BrainCircuit, 'Model exploration'],
          ['annotations', ClipboardCheck, 'Annotation review'], ['federated', ShieldAlert, 'Training & attacks'],
          ['unsupervised', Sparkles, 'Synthetic clusters']
        ].map(([key, Icon, label]) => <button key={key} className={`google-tab-btn ${activeTab === key ? 'active' : ''}`} aria-pressed={activeTab === key} onClick={() => setActiveTab(key)}><Icon size={16} />{label}</button>)}
        <button className="google-tab-btn" onClick={() => openModal('topology')}><Network size={16} />Architecture</button>
        <button className="google-tab-btn" onClick={() => openModal('papers')}><BookOpen size={16} />References</button>
        <button className={`google-tab-btn ${activeTab === 'integrations' ? 'active' : ''}`} aria-pressed={activeTab === 'integrations'} onClick={() => setActiveTab('integrations')}>Integrations</button>
        {session.auth_enabled && <button className={`google-tab-btn ${activeTab === 'security' ? 'active' : ''}`} aria-pressed={activeTab === 'security'} onClick={() => setActiveTab('security')}>Account security</button>}
        {capabilities.administer && session.auth_enabled && <button className={`google-tab-btn ${activeTab === 'accounts' ? 'active' : ''}`} aria-pressed={activeTab === 'accounts'} onClick={() => setActiveTab('accounts')}>Manage accounts</button>}
      </nav>
      {backendConnected === false && <div className="status-callout callout-rollback" role="status"><AlertTriangle size={20} /><span>Server unavailable. Previously loaded telemetry may be stale.</span><button className="btn" onClick={() => { refreshTelemetry(); loadCatalog() }}>Retry connection</button></div>}
      {errorMsg && <div className="status-callout callout-rollback" role="alert"><AlertTriangle size={20} /><span>{errorMsg}</span><button className="btn" aria-label="Dismiss error" onClick={() => setErrorMsg(null)}>Dismiss</button></div>}
      {(activeTab === 'overview' || activeTab === 'federated') && <>
        <MetricsGrid status={status} />
        <FederatedControls loadingStep={activeAction === 'step'} busy={Boolean(activeAction) || backendConnected !== true}
          handleSimStep={handleSimStep} selectedAttackType={selectedAttackType} setSelectedAttackType={setSelectedAttackType}
          status={status} daemonLoading={activeAction === 'daemon'} handleToggleDaemon={handleToggleDaemon} lastEvent={lastEvent} activeTab={activeTab}
          canSimulate={capabilities.simulate} canAdminister={capabilities.administer} />
      </>}
      <div className={`main-dashboard-grid ${activeTab !== 'overview' ? 'single-panel' : ''}`}>
        {(activeTab === 'overview' || activeTab === 'federated') && <div className="panel-section">
          <HospitalGrid filteredHospitals={filteredHospitals} hospitalFilter={hospitalFilter} setHospitalFilter={setHospitalFilter}
            searchQuery={searchQuery} setSearchQuery={setSearchQuery} attackActive={Boolean(status?.attack_mode && status.attack_mode !== 'None (Honest Epoch)')} />
          <LedgerStream events={status?.recent_events} latestHash={status?.latest_certified_hash} />
        </div>}
        {(activeTab === 'overview' || activeTab === 'inference') && <InferenceCopilot inferenceMode={inferenceMode} setInferenceMode={changeMode}
          selectedDiseaseFilter={selectedDiseaseFilter} setSelectedDiseaseFilter={changeDisease} setUploadModality={changeModality}
          uploadModality={uploadModality} uploadDisease={uploadDisease} setUploadDisease={changeUploadDisease} imageModel={status?.image_model} diseases={diseases} samples={samples} filteredSamples={filteredSamples}
          selectedSample={selectedSample} handlePredict={handlePredict} handleFileChange={handleFileChange}
          uploadPreview={uploadPreview} uploadedFile={uploadedFile} handlePredictImage={handlePredictImage}
          prediction={stalePrediction ? null : prediction} stalePrediction={stalePrediction} loadingPredict={loadingPredict} modelBusy={activeAction === 'step' || activeAction === 'reset'} canPredict={capabilities.predict} searchQuery={searchQuery} setSearchQuery={setSearchQuery} />}
      </div>
      {activeTab === 'annotations' && <AnnotationReview selectedSample={selectedSample} uploadedFile={uploadedFile} inferenceMode={inferenceMode} samples={samples}
        onSelectSample={sample => { invalidatePrediction(); setSelectedSample(sample) }} onFileChange={handleFileChange}
        onChangeMode={changeMode} diseases={diseases} uploadPreview={uploadPreview} session={session} capabilities={capabilities} />}
      {activeTab === 'accounts' && capabilities.administer && session.auth_enabled && <UserAdmin currentUser={session.user} />}
      {activeTab === 'integrations' && <IntegrationsPanel session={session} prediction={stalePrediction ? null : prediction} />}
      {activeTab === 'security' && session.auth_enabled && <AccountSecurity onSessionChange={onSessionChange} />}
      {(activeTab === 'overview' || activeTab === 'unsupervised') && <PhenotypesView unsupervised={unsupervised} />}
      <LiteratureModal show={modal === 'papers'} onClose={closeModal} />
      <TopologyModal show={modal === 'topology'} onClose={closeModal} topologyData={modalData} error={modalError} onRetry={() => openModal('topology')} />
      <CrmModal show={modal === 'crm'} onClose={closeModal} crmData={modalData} error={modalError} onRetry={() => openModal('crm')} />
    </div>
  )
}
