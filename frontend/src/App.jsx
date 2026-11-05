import React, { useState, useEffect } from 'react'
import {
  Activity,
  ShieldAlert,
  BrainCircuit,
  Sparkles,
  Network,
  BookOpen,
  AlertTriangle
} from 'lucide-react'
import './App.css'

import Navbar from './components/Navbar'
import MetricsGrid from './components/MetricsGrid'
import HospitalGrid from './components/HospitalGrid'
import LedgerStream from './components/LedgerStream'
import InferenceCopilot from './components/InferenceCopilot'
import FederatedControls from './components/FederatedControls'
import PhenotypesView from './components/PhenotypesView'
import { LiteratureModal, TopologyModal, CrmModal } from './components/Modals'

export default function App() {
  const [status, setStatus] = useState(null)
  const [hospitals, setHospitals] = useState([])
  const [samples, setSamples] = useState([])
  const [selectedSample, setSelectedSample] = useState(null)
  const [prediction, setPrediction] = useState(null)
  const [loadingStep, setLoadingStep] = useState(false)
  const [loadingPredict, setLoadingPredict] = useState(false)
  const [lastEvent, setLastEvent] = useState(null)
  const [showPapersModal, setShowPapersModal] = useState(false)
  const [errorMsg, setErrorMsg] = useState(null)
  const [unsupervised, setUnsupervised] = useState(null)
  const [daemonLoading, setDaemonLoading] = useState(false)
  const [inferenceMode, setInferenceMode] = useState('preset') // 'preset' | 'upload'
  const [uploadedFile, setUploadedFile] = useState(null)
  const [uploadPreview, setUploadPreview] = useState(null)
  const [uploadModality, setUploadModality] = useState('oncology')
  const [loadingUpload, setLoadingUpload] = useState(false)
  const [showTopologyModal, setShowTopologyModal] = useState(false)
  const [showCrmModal, setShowCrmModal] = useState(false)
  const [topologyData, setTopologyData] = useState(null)
  const [crmData, setCrmData] = useState(null)
  const [diseases, setDiseases] = useState([])
  const [selectedDiseaseFilter, setSelectedDiseaseFilter] = useState('all')

  // Google Navigation & Search State
  const [activeTab, setActiveTab] = useState('overview') // 'overview' | 'inference' | 'federated' | 'unsupervised' | 'topology' | 'papers'
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedAttackType, setSelectedAttackType] = useState('stealth_evasion')
  const [hospitalFilter, setHospitalFilter] = useState('all') // 'all' | 'honest' | 'quarantined' | 'compromised'
  const [backendConnected, setBackendConnected] = useState(true)

  // Fetch initial system telemetry
  const fetchStatus = async () => {
    try {
      const res = await fetch('/api/status')
      if (res.ok) {
        const data = await res.json()
        setStatus(data)
        setBackendConnected(true)
      } else {
        setBackendConnected(false)
      }
    } catch {
      setBackendConnected(false)
    }
  }

  const fetchHospitals = async () => {
    try {
      const res = await fetch('/api/hospitals')
      if (res.ok) {
        const data = await res.json()
        setHospitals(data.hospitals || [])
      }
    } catch (err) {
      console.error('Error fetching hospitals:', err)
    }
  }

  const fetchDiseases = async () => {
    try {
      const res = await fetch('/api/diseases')
      if (res.ok) {
        const data = await res.json()
        setDiseases(data.disease_list || [])
      }
    } catch (err) {
      console.error('Error fetching diseases:', err)
    }
  }

  const fetchSamples = async () => {
    try {
      const res = await fetch('/api/samples')
      if (res.ok) {
        const data = await res.json()
        const smps = data.samples || []
        setSamples(smps)
        if (smps.length > 0 && !selectedSample) {
          setSelectedSample(smps[0])
        }
      }
    } catch (err) {
      console.error('Error fetching samples:', err)
    }
  }

  const fetchUnsupervised = async () => {
    try {
      const res = await fetch('/api/unsupervised/clusters')
      if (res.ok) {
        const data = await res.json()
        setUnsupervised(data)
      }
    } catch (err) {
      console.error('Error fetching unsupervised clusters:', err)
    }
  }

  const handleToggleDaemon = async () => {
    setDaemonLoading(true)
    try {
      const isRunning = status?.daemon?.daemon_active
      const endpoint = isRunning ? '/api/daemon/stop' : '/api/daemon/start'
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ interval_seconds: 1800 })
      })
      if (res.ok) {
        await fetchStatus()
      }
    } catch (err) {
      console.error('Daemon toggle error:', err)
    } finally {
      setDaemonLoading(false)
    }
  }

  useEffect(() => {
    const loadAll = async () => {
      await Promise.all([
        fetchStatus(),
        fetchHospitals(),
        fetchSamples(),
        fetchDiseases(),
        fetchUnsupervised()
      ])
    }
    loadAll()

    const timer = setInterval(() => {
      fetchStatus()
      fetchHospitals()
    }, 4000)
    return () => clearInterval(timer)
    // oxlint-disable-next-line react-hooks/exhaustive-deps
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Execute FL simulation step
  const handleSimStep = async (injectAttack = false) => {
    setLoadingStep(true)
    setErrorMsg(null)
    try {
      const res = await fetch('/api/simulate-step', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ inject_attack: injectAttack, attack_type: selectedAttackType })
      })
      if (!res.ok) throw new Error('Simulation step failed')
      const data = await res.json()
      setLastEvent(data)
      await fetchStatus()
      await fetchHospitals()
    } catch (err) {
      setErrorMsg(err.message)
    } finally {
      setLoadingStep(false)
    }
  }

  // Reset simulation
  const handleReset = async () => {
    if (!window.confirm('Reset platform to Genesis Round 1 state?')) return
    try {
      const res = await fetch('/api/reset', { method: 'POST' })
      if (res.ok) {
        setLastEvent(null)
        setPrediction(null)
        await fetchStatus()
        await fetchHospitals()
      }
    } catch (err) {
      console.error('Error resetting simulation:', err)
    }
  }

  // Run Biopsy Prediction
  const handlePredict = async (sample) => {
    const target = sample || selectedSample
    if (!target) return
    setSelectedSample(target)
    setLoadingPredict(true)
    try {
      const res = await fetch('/api/predict', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          features: target.features,
          modality: target.modality || 'oncology',
          disease: target.disease || (selectedDiseaseFilter !== 'all' ? selectedDiseaseFilter : undefined)
        })
      })
      if (!res.ok) throw new Error('Inference server failed')
      const data = await res.json()
      setPrediction(data)
    } catch (err) {
      setErrorMsg(err.message)
    } finally {
      setLoadingPredict(false)
    }
  }

  // Handle local image file selection
  const handleFileChange = (e) => {
    const file = e.target.files[0]
    if (file) {
      setUploadedFile(file)
      const reader = new FileReader()
      reader.onloadend = () => {
        setUploadPreview(reader.result)
      }
      reader.readAsDataURL(file)
    }
  }

  // Upload and infer custom image
  const handlePredictImage = async () => {
    if (!uploadedFile) return
    setLoadingUpload(true)
    setErrorMsg(null)
    try {
      const formData = new FormData()
      formData.append('file', uploadedFile)
      formData.append('modality', uploadModality)
      if (selectedDiseaseFilter !== 'all') {
        formData.append('disease', selectedDiseaseFilter)
      }

      const res = await fetch('/api/predict-image', {
        method: 'POST',
        body: formData
      })
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}))
        throw new Error(errData.detail || 'Image inference failed')
      }
      const data = await res.json()
      setPrediction(data)
    } catch (err) {
      setErrorMsg(err.message)
    } finally {
      setLoadingUpload(false)
    }
  }

  // Export Cryptographic Audit Dossier JSON
  const handleExportAudit = async () => {
    try {
      const res = await fetch('/api/audit-export')
      if (res.ok) {
        const data = await res.json()
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `Blockchain_FL_Audit_Ledger_Round_${status?.current_round || 1}.json`
        a.click()
        URL.revokeObjectURL(url)
      }
    } catch (e) {
      console.error('Audit export error:', e)
    }
  }

  // Open Network Topology Mesh & RBAC Explorer
  const handleOpenTopology = async () => {
    setShowTopologyModal(true)
    if (!topologyData) {
      try {
        const res = await fetch('/api/network/topology')
        if (res.ok) setTopologyData(await res.json())
      } catch (e) {
        console.error('Topology fetch error:', e)
      }
    }
  }

  // Open Patient CRM & ABHA Consent Explorer
  const handleOpenCrm = async () => {
    setShowCrmModal(true)
    if (!crmData) {
      try {
        const res = await fetch('/api/crm/patients')
        if (res.ok) setCrmData(await res.json())
      } catch (e) {
        console.error('CRM fetch error:', e)
      }
    }
  }

  // Filtered Hospital List based on search and status filter
  const filteredHospitals = hospitals.filter((h) => {
    const q = searchQuery.toLowerCase().trim()
    const matchesSearch =
      !q ||
      h.name.toLowerCase().includes(q) ||
      h.scanner.toLowerCase().includes(q) ||
      h.role.toLowerCase().includes(q) ||
      `center ${h.center_number}`.toLowerCase().includes(q)

    let matchesFilter = true
    if (hospitalFilter === 'honest') matchesFilter = !h.is_quarantined && !h.is_byzantine
    if (hospitalFilter === 'quarantined') matchesFilter = h.is_quarantined
    if (hospitalFilter === 'compromised') matchesFilter = h.is_byzantine

    return matchesSearch && matchesFilter
  })

  // Filtered Patient Samples based on 5-disease selection and search query
  const filteredSamples = samples.filter((s) => {
    const q = searchQuery.toLowerCase().trim()
    const matchesSearch = !q || s.label.toLowerCase().includes(q) || s.description.toLowerCase().includes(q) || s.modality.toLowerCase().includes(q)
    const matchesDisease = selectedDiseaseFilter === 'all' || s.disease === selectedDiseaseFilter
    return matchesSearch && matchesDisease
  })

  const papersData = [
    {
      id: '2205.11096',
      title: 'FedNorm: Modality-Based Normalization for Federated Learning in Medical Imaging',
      authors: 'Mostafa El-Khamy et al. (arXiv:2205.11096)',
      gap: 'Addresses scanner heterogeneity (CT/MRI/Histology) but provides zero defense against adversarial Byzantine poisoning.',
      solution: 'Our framework embeds multi-scanner profiling (Hamamatsu, Aperio, Philips) with FLTrust and dynamic rollback thresholds.'
    },
    {
      id: '2304.13360',
      title: 'Blockchain-based Federated Learning with SMPC Model Verification Against Poisoning Attack',
      authors: 'Kalapaaking, Khalil, Yi (arXiv:2304.13360)',
      gap: 'Extreme cryptographic SMPC computation latency (minutes-to-hours per round) for high-resolution oncology models.',
      solution: 'Decouples heavy weights off-chain; leverages fast trust bootstrapping with lightweight SHA-256 state anchoring.'
    },
    {
      id: '2307.00543',
      title: 'Defending Against Poisoning Attacks in Federated Learning with Blockchain',
      authors: 'Dong, Wang, Sun, Kampffmeyer, Knottenbelt, Xing (IEEE TAI 2023)',
      gap: 'Quadratic O(N^2) peer validation bandwidth overhead; no state recovery or parameter rollback mechanism if attack slips.',
      solution: 'Replaces O(N^2) voting with rotating M-of-N Validator Committee and introduces autonomous state rollback.'
    },
    {
      id: '2310.13403',
      title: 'BRFL: A Blockchain-based Byzantine-Robust Federated Learning Model',
      authors: 'Li, Xia, Li, Wang (JPDC 2023 / arXiv:2310.13403)',
      gap: 'Spectral clustering fails under non-IID cancer distributions; passive on-chain logging without automated rollback.',
      solution: 'Uses clean server root vector for trust scoring; triggers multi-validator rollback on EMA performance degradation.'
    },
    {
      id: '2312.00035',
      title: 'FBChain: Efficient Blockchain FL with Accurate Model Verification',
      authors: 'Xu, Wang, Guo, et al. (arXiv:2312.00035)',
      gap: 'Rigid static validation thresholds penalize honest models early; no state rollback mechanism.',
      solution: 'Dynamic adaptive thresholds with full state dictionary backtracking to last certified checkpoint.'
    },
    {
      id: 'applsci-15-05472',
      title: 'Privacy-Preserving Poisoning-Resistant Blockchain-Based FL for IoMT (PPBFL)',
      authors: 'MDPI Applied Sciences, 2025 (applsci-15-05472)',
      gap: 'Proactive-only defense: when subtle slow-poisoning stealth attacks pass, the global model remains permanently poisoned.',
      solution: 'Closed-loop architecture: First-line FLTrust filter + Second-line Validator Committee state rollback & stake slashing.'
    }
  ]

  return (
    <div className="app-container">
      {/* Top Header / Google App Bar */}
      <Navbar
        searchQuery={searchQuery}
        setSearchQuery={setSearchQuery}
        backendConnected={backendConnected}
        onOpenPapers={() => setShowPapersModal(true)}
        onOpenTopology={handleOpenTopology}
        onOpenCrm={handleOpenCrm}
        onExportAudit={handleExportAudit}
        onResetSim={handleReset}
      />

      {/* Google Tab Navigation */}
      <nav className="google-tab-nav" aria-label="Dashboard Sections">
        <button
          className={`google-tab-btn ${activeTab === 'overview' ? 'active' : ''}`}
          onClick={() => setActiveTab('overview')}
        >
          <Activity size={16} />
          <span>Dashboard Overview</span>
        </button>

        <button
          className={`google-tab-btn ${activeTab === 'inference' ? 'active' : ''}`}
          onClick={() => setActiveTab('inference')}
        >
          <BrainCircuit size={16} />
          <span>Clinical Copilot & Grad-CAM</span>
        </button>

        <button
          className={`google-tab-btn ${activeTab === 'federated' ? 'active' : ''}`}
          onClick={() => setActiveTab('federated')}
        >
          <ShieldAlert size={16} />
          <span>Federated Training & Attacks</span>
        </button>

        <button
          className={`google-tab-btn ${activeTab === 'unsupervised' ? 'active' : ''}`}
          onClick={() => setActiveTab('unsupervised')}
        >
          <Sparkles size={16} />
          <span>Unsupervised Phenotypes (K-Means)</span>
        </button>

        <button
          className={`google-tab-btn ${activeTab === 'topology' ? 'active' : ''}`}
          onClick={() => setActiveTab('topology')}
        >
          <Network size={16} />
          <span>Consortium Mesh & CRM</span>
        </button>

        <button
          className={`google-tab-btn ${activeTab === 'papers' ? 'active' : ''}`}
          onClick={() => setActiveTab('papers')}
        >
          <BookOpen size={16} />
          <span>Thesis Literature Defense</span>
        </button>
      </nav>

      {!backendConnected && (
        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
          padding: '12px 18px',
          background: 'rgba(234, 67, 53, 0.12)',
          border: '1px solid var(--google-red)',
          borderRadius: '12px',
          color: 'var(--google-red)',
          fontSize: '0.88rem',
          fontWeight: 600
        }}>
          <AlertTriangle size={18} />
          <span>Connection Alert: FastAPI backend server at :8000 is unreachable. Live simulation data is paused.</span>
          <button
            onClick={() => { fetchStatus(); fetchHospitals(); fetchSamples(); }}
            className="btn"
            style={{
              marginLeft: 'auto',
              padding: '4px 12px',
              fontSize: '0.78rem',
              borderColor: 'var(--google-red)',
              color: 'var(--google-red)'
            }}
          >
            Retry Connection
          </button>
        </div>
      )}

      {errorMsg && (
        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
          padding: '12px 18px',
          background: 'rgba(234, 67, 53, 0.12)',
          border: '1px solid var(--google-red)',
          borderRadius: '12px',
          color: 'var(--google-red)',
          fontSize: '0.88rem',
          fontWeight: 600
        }}>
          <AlertTriangle size={18} />
          <span>Simulation Alert: {errorMsg}</span>
          <button
            onClick={() => setErrorMsg(null)}
            style={{
              marginLeft: 'auto',
              background: 'none',
              border: 'none',
              color: 'inherit',
              cursor: 'pointer',
              fontWeight: 700
            }}
          >
            ✕
          </button>
        </div>
      )}

      {/* Key System Metrics Grid */}
      <MetricsGrid status={status} />

      {/* Federated Controls & Attack Injector */}
      <FederatedControls
        loadingStep={loadingStep}
        handleSimStep={handleSimStep}
        selectedAttackType={selectedAttackType}
        setSelectedAttackType={setSelectedAttackType}
        status={status}
        daemonLoading={daemonLoading}
        handleToggleDaemon={handleToggleDaemon}
        lastEvent={lastEvent}
        activeTab={activeTab}
      />

      {/* Main Dashboard 2-Column Section */}
      <div className="main-dashboard-grid">
        {/* Left Column: Consortium Grid & Ledger */}
        {(activeTab === 'overview' || activeTab === 'federated' || activeTab === 'topology') && (
          <div className="panel-section">
            <HospitalGrid
              filteredHospitals={filteredHospitals}
              hospitalFilter={hospitalFilter}
              setHospitalFilter={setHospitalFilter}
              searchQuery={searchQuery}
              setSearchQuery={setSearchQuery}
              attackActive={status?.attack_mode !== 'None (Honest Epoch)'}
            />

            <LedgerStream
              events={status?.recent_events}
              latestHash={status?.latest_certified_hash}
            />
          </div>
        )}

        {/* Right Column: Diagnostic Copilot & Inference Gateway */}
        {(activeTab === 'overview' || activeTab === 'inference') && (
          <div className="panel-section">
            <InferenceCopilot
              inferenceMode={inferenceMode}
              setInferenceMode={setInferenceMode}
              selectedDiseaseFilter={selectedDiseaseFilter}
              setSelectedDiseaseFilter={setSelectedDiseaseFilter}
              setUploadModality={setUploadModality}
              uploadModality={uploadModality}
              diseases={diseases}
              samples={samples}
              filteredSamples={filteredSamples}
              selectedSample={selectedSample}
              setSelectedSample={setSelectedSample}
              handlePredict={handlePredict}
              handleFileChange={handleFileChange}
              uploadPreview={uploadPreview}
              uploadedFile={uploadedFile}
              handlePredictImage={handlePredictImage}
              loadingUpload={loadingUpload}
              prediction={prediction}
              loadingPredict={loadingPredict}
              searchQuery={searchQuery}
              setSearchQuery={setSearchQuery}
            />
          </div>
        )}
      </div>

      {/* Unsupervised Disease Phenotype Discovery Tab */}
      {(activeTab === 'overview' || activeTab === 'unsupervised') && (
        <PhenotypesView unsupervised={unsupervised} />
      )}

      {/* Modals */}
      <LiteratureModal
        show={showPapersModal}
        onClose={() => setShowPapersModal(false)}
        papersData={papersData}
      />

      <TopologyModal
        show={showTopologyModal}
        onClose={() => setShowTopologyModal(false)}
        topologyData={topologyData}
      />

      <CrmModal
        show={showCrmModal}
        onClose={() => setShowCrmModal(false)}
        crmData={crmData}
      />
    </div>
  )
}
