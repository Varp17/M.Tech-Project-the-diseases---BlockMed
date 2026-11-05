import React from 'react'
import {
  BrainCircuit,
  Search,
  UploadCloud,
  Lock,
  Activity
} from 'lucide-react'

export default function InferenceCopilot({
  inferenceMode,
  setInferenceMode,
  selectedDiseaseFilter,
  setSelectedDiseaseFilter,
  setUploadModality,
  uploadModality,
  diseases,
  samples,
  filteredSamples,
  selectedSample,
  setSelectedSample,
  handlePredict,
  handleFileChange,
  uploadPreview,
  uploadedFile,
  handlePredictImage,
  loadingUpload,
  prediction,
  loadingPredict,
  searchQuery,
  setSearchQuery
}) {
  return (
    <div className="section-card">
      <div className="section-header">
        <div className="section-title">
          <BrainCircuit size={18} color="var(--google-blue)" />
          <span>Interactive Clinical Diagnostic Copilot</span>
        </div>
        <div style={{ display: 'flex', gap: '4px' }}>
          <button
            type="button"
            className={`preset-chip ${inferenceMode === 'preset' ? 'active' : ''}`}
            onClick={() => setInferenceMode('preset')}
            aria-label="Preset biopsy patient profiles"
          >
            <span>Preset Biopsies</span>
          </button>
          <button
            type="button"
            className={`preset-chip ${inferenceMode === 'upload' ? 'active' : ''}`}
            onClick={() => setInferenceMode('upload')}
            aria-label="Upload custom patient scan or photo"
          >
            <span>Custom Patient Scan</span>
          </button>
        </div>
      </div>

      <div className="panel-body">
        {inferenceMode === 'preset' ? (
          <>
            {/* Multi-Disease Filter Chips */}
            <div style={{ marginBottom: '14px', padding: '12px 14px', background: 'var(--bg-page)', borderRadius: '10px', border: '1px solid var(--border-light)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-primary)', textTransform: 'uppercase' }}>
                  Filter by Priority Disease:
                </span>
                <span style={{ fontSize: '0.72rem', color: 'var(--google-blue)', fontWeight: 600 }}>
                  5 Priority Modalities
                </span>
              </div>
              <div className="preset-chips" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'all' ? 'active' : ''}`}
                  onClick={() => setSelectedDiseaseFilter('all')}
                >
                  <span>All Diseases ({samples.length})</span>
                </button>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'breast_cancer' ? 'active' : ''}`}
                  onClick={() => {
                    setSelectedDiseaseFilter('breast_cancer')
                    const first = samples.find(s => s.disease === 'breast_cancer')
                    if (first) setSelectedSample(first)
                  }}
                >
                  <span>Breast Cancer (IDC/ILC)</span>
                </button>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'tuberculosis' ? 'active' : ''}`}
                  onClick={() => {
                    setSelectedDiseaseFilter('tuberculosis')
                    const first = samples.find(s => s.disease === 'tuberculosis')
                    if (first) setSelectedSample(first)
                  }}
                >
                  <span>Pulmonary TB (CXR)</span>
                </button>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'pneumonia' ? 'active' : ''}`}
                  onClick={() => {
                    setSelectedDiseaseFilter('pneumonia')
                    const first = samples.find(s => s.disease === 'pneumonia')
                    if (first) setSelectedSample(first)
                  }}
                >
                  <span>Bacterial Pneumonia</span>
                </button>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'melanoma' ? 'active' : ''}`}
                  onClick={() => {
                    setSelectedDiseaseFilter('melanoma')
                    const first = samples.find(s => s.disease === 'melanoma')
                    if (first) setSelectedSample(first)
                  }}
                >
                  <span>Cutaneous Melanoma</span>
                </button>
                <button
                  type="button"
                  className={`preset-chip ${selectedDiseaseFilter === 'diabetic_ulcer' ? 'active' : ''}`}
                  onClick={() => {
                    setSelectedDiseaseFilter('diabetic_ulcer')
                    const first = samples.find(s => s.disease === 'diabetic_ulcer')
                    if (first) setSelectedSample(first)
                  }}
                >
                  <span>Diabetic Foot Ulcer</span>
                </button>
              </div>

              {selectedDiseaseFilter !== 'all' && diseases.length > 0 && (() => {
                const dInfo = diseases.find(d => d.key === selectedDiseaseFilter)
                if (!dInfo) return null
                return (
                  <div style={{ marginTop: '10px', paddingTop: '8px', borderTop: '1px solid var(--border-light)', fontSize: '0.74rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--text-primary)', fontWeight: 600 }}>
                      <span>{dInfo.name}</span>
                      <span style={{ color: 'var(--google-blue)' }}>ICD-11: {dInfo.icd_11}</span>
                    </div>
                    <div style={{ color: 'var(--text-secondary)', marginTop: '2px' }}>
                      <strong>Benchmark:</strong> {dInfo.benchmark} • <strong>Scanner:</strong> {dInfo.scanner_specs}
                    </div>
                  </div>
                )
              })()}
            </div>

            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '12px' }}>
              Select a verified clinical patient sample to test the global federated oncology consensus model:
            </p>

            {/* Biopsy Preset Chips */}
            {filteredSamples.length === 0 ? (
              <div style={{
                padding: '20px 16px',
                textAlign: 'center',
                color: 'var(--text-secondary)',
                background: 'var(--bg-page)',
                borderRadius: '8px',
                border: '1px dashed var(--border-light)',
                marginBottom: '14px'
              }}>
                <Search size={22} style={{ opacity: 0.4, marginBottom: '4px' }} />
                <div style={{ fontWeight: 600, fontSize: '0.84rem', color: 'var(--text-primary)' }}>
                  No Biopsy Profiles Match Selection
                </div>
                <div style={{ fontSize: '0.76rem', marginTop: '2px' }}>
                  No cases match "{selectedDiseaseFilter}" with query "{searchQuery}".
                </div>
                <button
                  onClick={() => { setSelectedDiseaseFilter('all'); setSearchQuery(''); }}
                  className="btn"
                  style={{ marginTop: '8px', padding: '3px 12px', fontSize: '0.72rem' }}
                >
                  Show All Modalities
                </button>
              </div>
            ) : (
              <div className="preset-chips">
                {filteredSamples.map((s) => (
                  <button
                    key={s.id}
                    className={`preset-chip ${selectedSample?.id === s.id ? 'active' : ''}`}
                    onClick={() => handlePredict(s)}
                  >
                    <span style={{ opacity: 0.65, fontWeight: 700 }}>[{s.modality?.substring(0, 4).toUpperCase()}]</span>
                    <span>{s.label.split(':')[0]}</span>
                  </button>
                ))}
              </div>
            )}

            {selectedSample && (
              <div
                style={{
                  padding: '12px 16px',
                  borderRadius: '8px',
                  background: 'var(--bg-page)',
                  border: '1px solid var(--border-light)',
                  marginBottom: '16px'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ fontWeight: 700, fontSize: '0.86rem', color: 'var(--text-primary)' }}>
                    {selectedSample.label}
                  </div>
                  <span className="badge-tag" style={{ background: 'var(--google-blue-light)', color: 'var(--google-blue-text)' }}>
                    {selectedSample.modality_title}
                  </span>
                </div>
                <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: '4px 0 0 0' }}>
                  {selectedSample.description}
                </p>
              </div>
            )}

            <button
              id="btn-run-inference"
              className="btn btn-primary"
              style={{ width: '100%', justifyContent: 'center', padding: '10px' }}
              disabled={loadingPredict || !selectedSample}
              onClick={() => handlePredict(selectedSample)}
              aria-label="Execute diagnostic consensus inference"
            >
              <Activity size={16} />
              <span>{loadingPredict ? 'Evaluating Consensus...' : 'Execute Diagnostic Consensus Inference'}</span>
            </button>
          </>
        ) : (
          <>
            {/* Custom Upload Mode */}
            <div style={{ marginBottom: '12px' }}>
              <label style={{ display: 'block', fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '6px' }}>
                Clinical Modality:
              </label>
              <select
                value={uploadModality}
                onChange={(e) => setUploadModality(e.target.value)}
                className="attack-select"
                style={{ width: '100%', borderRadius: '8px' }}
                aria-label="Select clinical modality"
              >
                <option value="oncology">Histopathology / Biopsy Slide (Breast Carcinoma IDC/ILC)</option>
                <option value="pulmonary">Chest Radiography CXR (Pulmonary TB & Bacterial Pneumonia)</option>
                <option value="dermatology">Dermoscopy / Clinical Lesion Photo (Cutaneous Melanoma & Diabetic Ulcer)</option>
                <option value="cardiometabolic">Blood Smear / Microscopic Cytology (Cardiometabolic & Sepsis)</option>
              </select>
            </div>

            <div className="upload-dropzone">
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={handleFileChange}
                id="patient-photo-input"
                aria-label="Upload patient scan or photo"
                style={{
                  position: 'absolute',
                  inset: 0,
                  opacity: 0,
                  cursor: 'pointer',
                  width: '100%',
                  height: '100%'
                }}
              />
              {uploadPreview ? (
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '8px' }}>
                  <img
                    src={uploadPreview}
                    alt="Patient Photo Preview"
                    style={{ maxHeight: '140px', maxWidth: '100%', borderRadius: '6px', border: '1px solid var(--border-light)' }}
                  />
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-primary)', fontWeight: 600 }}>
                    {uploadedFile?.name} ({((uploadedFile?.size || 0) / 1024).toFixed(1)} KB)
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '0.72rem', color: 'var(--google-green)', fontWeight: 600 }}>
                    <Lock size={12} />
                    <span>EXIF Privacy Sanitization Active (DISHA/HIPAA Compliant)</span>
                  </div>
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '6px' }}>
                  <UploadCloud size={32} color="var(--google-blue)" />
                  <div style={{ fontSize: '0.84rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                    Drag & drop or click to upload patient photo / scan
                  </div>
                  <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                    Supports JPEG, PNG, WebP (EXIF metadata stripped before edge ingestion)
                  </div>
                </div>
              )}
            </div>

            <button
              id="btn-run-image-inference"
              className="btn btn-primary"
              style={{ width: '100%', justifyContent: 'center', padding: '10px', marginTop: '12px' }}
              disabled={loadingUpload || !uploadedFile}
              onClick={handlePredictImage}
              aria-label="Analyze patient image via edge extractor"
            >
              <Activity size={16} />
              <span>{loadingUpload ? 'Extracting Optical Tensors & Inferring...' : 'Analyze Patient Image via Edge Extractor'}</span>
            </button>
          </>
        )}

        {/* Prediction Results Card */}
        {prediction && (() => {
          const isPos = ['MALIGNANT', 'PATHOLOGICAL INFILTRATE DETECTED', 'HIGH-RISK LESION', 'CRITICAL METABOLIC RISK'].includes(prediction.prediction);
          return (
            <div className="prediction-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', textTransform: 'uppercase', fontWeight: 600 }}>
                    Diagnostic Consensus ({prediction.modality || 'Oncology'})
                  </div>
                  <div
                    style={{
                      fontSize: '1.35rem',
                      fontWeight: 800,
                      color: isPos ? 'var(--google-red)' : 'var(--google-green)',
                      marginTop: '2px'
                    }}
                  >
                    {prediction.prediction}
                  </div>
                </div>

                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', fontWeight: 600 }}>CONFIDENCE</div>
                  <div className="font-mono" style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--google-blue)' }}>
                    {prediction.confidence_percent}%
                  </div>
                </div>
              </div>

              {/* Malignancy probability bar */}
              <div className="prob-bar-container">
                <div
                  className="prob-bar-fill"
                  style={{
                    width: `${prediction.confidence_percent}%`,
                    background: isPos
                      ? 'linear-gradient(90deg, #f9ab00, #d93025)'
                      : 'linear-gradient(90deg, #1a73e8, #1e8e3e)'
                  }}
                ></div>
              </div>

              <div style={{ fontSize: '0.8rem', color: 'var(--text-primary)', marginTop: '8px' }}>
                <strong>Clinical Action:</strong> {prediction.clinical_recommendation}
              </div>

              {/* Extracted Edge Optical Density Stats (For Image Uploads) */}
              {prediction.image_metadata && (
                <div
                  style={{
                    marginTop: '10px',
                    padding: '10px 12px',
                    borderRadius: '8px',
                    background: 'var(--google-green-light)',
                    border: '1px solid rgba(30, 142, 62, 0.25)',
                    fontSize: '0.75rem'
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                    <strong style={{ color: 'var(--google-green-text)' }}>Edge Optical Feature Extraction:</strong>
                    <span style={{ color: 'var(--text-secondary)' }}>
                      Input: {prediction.image_metadata.processed_size?.join('x')} px (EXIF Scrubbed)
                    </span>
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '4px', color: 'var(--text-primary)' }}>
                    <div>• Mean Optical Density: <strong>{prediction.image_metadata.mean_optical_density}</strong></div>
                    <div>• Optical Density Std: <strong>{prediction.image_metadata.optical_density_std}</strong></div>
                    <div>• Pleomorphism Score: <strong>{prediction.image_metadata.nuclear_pleomorphism_score}</strong></div>
                    <div>• Gradient Energy: <strong>{prediction.image_metadata.gradient_energy}</strong></div>
                  </div>
                </div>
              )}

              {/* Medical Student & Resident Study Notes */}
              {prediction.student_study_notes && (
                <div
                  style={{
                    marginTop: '12px',
                    padding: '10px 14px',
                    borderRadius: '8px',
                    background: 'var(--google-blue-light)',
                    border: '1px solid rgba(26, 115, 232, 0.2)',
                    fontSize: '0.76rem'
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--google-blue-text)', fontWeight: 700, marginBottom: '4px' }}>
                    <BrainCircuit size={15} />
                    <span>Medical Student Educational Study Notes</span>
                  </div>
                  <div style={{ color: 'var(--text-primary)', lineHeight: '1.45' }}>
                    {prediction.student_study_notes}
                  </div>
                </div>
              )}

              {/* Historical Case Memory Matching Precedents */}
              {prediction.similar_historical_cases?.length > 0 && (
                <div
                  style={{
                    marginTop: '12px',
                    padding: '10px 14px',
                    borderRadius: '8px',
                    background: 'var(--bg-page)',
                    border: '1px solid var(--border-light)',
                    fontSize: '0.76rem'
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--google-purple)', fontWeight: 700, marginBottom: '6px' }}>
                    <Activity size={15} />
                    <span>Top Similar Historical Registry Cases (Cosine Vector Match)</span>
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                    {prediction.similar_historical_cases.map((hc, idx) => (
                      <div key={idx} style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: '6px', border: '1px solid var(--border-light)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '2px' }}>
                          <strong style={{ color: 'var(--text-primary)' }}>{hc.case_id} ({hc.hospital})</strong>
                          <span style={{ color: 'var(--google-green)', fontWeight: 700 }}>
                            {hc.similarity_score_percent}% Match
                          </span>
                        </div>
                        <div style={{ color: 'var(--text-secondary)' }}>
                          <strong>Prior Diagnosis:</strong> {hc.historical_diagnosis} (Age {hc.age})
                        </div>
                        <div style={{ color: 'var(--text-secondary)', marginTop: '2px' }}>
                          <strong>Treatment & Outcome:</strong> {hc.treatment_administered} → <em>{hc.confirmed_clinical_outcome}</em>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Grad-CAM Whole-Slide Attention Heatmap */}
              {prediction.grad_cam_heatmap_b64 && (
                <div className="heatmap-box">
                  <div
                    style={{
                      fontSize: '0.78rem',
                      color: 'var(--google-blue)',
                      fontWeight: 700,
                      marginBottom: '6px'
                    }}
                  >
                    Grad-CAM Whole-Slide Attention Heatmap (Interpretable AI)
                  </div>
                  <img
                    className="heatmap-img"
                    src={prediction.grad_cam_heatmap_b64.startsWith('data:') ? prediction.grad_cam_heatmap_b64 : `data:image/png;base64,${prediction.grad_cam_heatmap_b64}`}
                    alt="Grad-CAM Pathology Attention Heatmap"
                  />
                </div>
              )}
            </div>
          );
        })()}
      </div>
    </div>
  )
}

