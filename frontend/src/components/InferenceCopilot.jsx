import { Activity, BrainCircuit, UploadCloud } from 'lucide-react'
import { IMAGE_DISEASES, predictionPresentation } from '../api'

export default function InferenceCopilot({ inferenceMode, setInferenceMode, selectedDiseaseFilter, setSelectedDiseaseFilter,
  setUploadModality, uploadModality, uploadDisease, setUploadDisease, imageModel, diseases, samples, filteredSamples, selectedSample, handlePredict, handleFileChange,
  uploadPreview, uploadedFile, handlePredictImage, prediction, stalePrediction, loadingPredict, modelBusy, canPredict, searchQuery, setSearchQuery }) {
  const presentation = prediction ? predictionPresentation(prediction) : null
  return (
    <section className="section-card" aria-label="Research model exploration">
      <div className="section-header"><div className="section-title"><BrainCircuit size={18} /><span>Model exploration</span></div></div>
      <div className="panel-body">
        {!canPredict && <p className="permission-note">Viewer access: you can read the workspace. A researcher or reviewer account is required to run model requests.</p>}
        <div className="preset-chips">
          <button className={`preset-chip ${inferenceMode === 'preset' ? 'active' : ''}`} aria-pressed={inferenceMode === 'preset'} onClick={() => setInferenceMode('preset')}>Synthetic samples</button>
          <button className={`preset-chip ${inferenceMode === 'upload' ? 'active' : ''}`} aria-pressed={inferenceMode === 'upload'} onClick={() => setInferenceMode('upload')}>Image inspection</button>
        </div>
        {inferenceMode === 'preset' ? <>
          <p className="helper-text">These generated feature vectors test the federated learning pipeline. Disease names describe demonstration groups; the model has no validated disease recognition capability.</p>
          <label className="form-field">Demonstration group
            <select className="attack-select" value={selectedDiseaseFilter} onChange={event => setSelectedDiseaseFilter(event.target.value)}>
              <option value="all">All groups ({samples.length})</option>
              {diseases.map(disease => <option key={disease.key} value={disease.key}>{disease.name}</option>)}
            </select>
          </label>
          <div className="preset-chips">
            {filteredSamples.map(sample => <button key={sample.id} className={`preset-chip ${selectedSample?.id === sample.id ? 'active' : ''}`}
              aria-pressed={selectedSample?.id === sample.id} disabled={modelBusy || !canPredict} onClick={() => handlePredict(sample)}>{sample.label}</button>)}
          </div>
          {!filteredSamples.length && <div className="empty-state"><p>No samples match this group and search.</p><button className="btn" onClick={() => { setSelectedDiseaseFilter('all'); setSearchQuery('') }}>Show all samples</button></div>}
          {selectedSample && <div className="input-summary"><strong>Selected synthetic sample:</strong> {selectedSample.label}<br /><small>ID: {selectedSample.id} · Group: {selectedSample.disease}</small></div>}
          <button className="btn btn-primary" disabled={!canPredict || modelBusy || loadingPredict || !selectedSample} onClick={() => handlePredict(selectedSample)}><Activity size={16} />{modelBusy ? 'Model update in progress…' : loadingPredict ? 'Evaluating…' : 'Evaluate synthetic sample'}</button>
          {searchQuery && <p className="helper-text">Search filter: {searchQuery}</p>}
        </> : <>
          <p className="helper-text">Image classification is available only when a compatible research model is configured. Otherwise inspection returns descriptive image statistics and abstains. These models are uncalibrated and cannot support clinical diagnosis. Inference-only uploads are never saved to intake storage or entered into training; use the Image intake tab to submit de-identified research images for review.</p>
          <label className="form-field">Image modality
            <select className="attack-select" value={uploadModality} onChange={event => setUploadModality(event.target.value)}>
              <option value="oncology">Histopathology</option><option value="pulmonary">Chest radiograph</option>
              <option value="dermatology">Dermoscopy / skin image</option>
            </select>
          </label>
          <label className="form-field">Image disease group
            <select className="attack-select" value={uploadDisease} onChange={event => setUploadDisease(event.target.value)}>
              {(IMAGE_DISEASES[uploadModality] || []).map(key => <option key={key} value={key}>{diseases.find(disease => disease.key === key)?.name || key.replaceAll('_', ' ')}</option>)}
            </select>
          </label>
          <p className="helper-text">Research model: {imageModel?.available ? `${imageModel.model_id} · ${imageModel.disease}` : 'Unavailable'}. A missing or mismatched model abstains.</p>
          {imageModel?.available && <p className="helper-text">Input scope: {imageModel.input_scope || 'Declared research task only; external generalization is unverified.'} Training source: {imageModel.training_source || 'See the model manifest'}.</p>}
          <label className="upload-dropzone file-picker" htmlFor="patient-photo-input">
            <input type="file" accept="image/png,image/jpeg,image/webp" id="patient-photo-input" onChange={handleFileChange} disabled={!canPredict} />
            {uploadPreview ? <img className="upload-preview" src={uploadPreview} alt="Selected research image" /> : <UploadCloud size={32} />}
            <span>{uploadedFile ? `${uploadedFile.name} (${(uploadedFile.size / 1024).toFixed(1)} KiB)` : 'Choose a JPEG, PNG, or WebP image (up to 10 MiB)'}</span>
          </label>
          <button className="btn btn-primary" disabled={!canPredict || modelBusy || loadingPredict || !uploadedFile} onClick={handlePredictImage}><Activity size={16} />{modelBusy ? 'Model update in progress…' : loadingPredict ? 'Inspecting…' : 'Inspect image and model availability'}</button>
        </>}
        {stalePrediction && <p role="status" className="helper-text">The federated model advanced after this result. Evaluate the sample again to use the current checkpoint.</p>}
        {prediction && <div className="prediction-card" role="status" aria-live="polite">
          <p className="helper-text">Result for: <strong>{prediction.input_label}</strong></p>
          <h3 style={{ color: presentation.tone }}>{presentation.heading}</h3>
          {presentation.available ? <>
            <p>{presentation.scoreLabel}: <strong>{presentation.score.toFixed(2)}%</strong></p>
            <div className="prob-bar-container" aria-hidden="true"><div className="prob-bar-fill" style={{ width: `${presentation.score}%`, background: presentation.tone }} /></div>
            <p className="helper-text">{presentation.kind === 'research_image' ? 'Uncalibrated research model score. This is not a diagnosis or a validated probability of disease.' : 'Uncalibrated simulation score. It is not a probability of disease.'}</p>
          </> : <p>{prediction.abstention_reason || 'A validated model result is unavailable for this input.'}</p>}
          <dl className="result-metadata">
            <div><dt>Source</dt><dd>{prediction.data_source || 'Research simulation'}</dd></div>
            <div><dt>Model</dt><dd>{prediction.model_version || 'Unavailable'}</dd></div>
            {typeof prediction.model_round === 'number' && <div><dt>Checkpoint round</dt><dd>{prediction.model_round}</dd></div>}
            {prediction.model_state_hash && <div><dt>Checkpoint hash</dt><dd className="font-mono">{prediction.model_state_hash}</dd></div>}
            {prediction.model_disease && <div><dt>Model disease group</dt><dd>{prediction.model_disease}</dd></div>}
            <div><dt>Clinical validation</dt><dd>Unavailable</dd></div>
          </dl>
          {prediction.image_metadata && <details><summary>Descriptive image statistics</summary><pre className="metadata-json">{JSON.stringify(prediction.image_metadata, null, 2)}</pre></details>}
          {presentation.kind === 'research_image' && prediction.provenance && <details><summary>Research model provenance</summary><pre className="metadata-json">{JSON.stringify(prediction.provenance, null, 2)}</pre></details>}
          <p className="helper-text">{prediction.explanation_reason || 'Spatial explanations are unavailable because no spatial image model is installed.'}</p>
          {prediction.explanation?.available && prediction.grad_cam_heatmap_b64 && <details><summary>Model-derived Grad-CAM on the processed image</summary><img className="upload-preview" src={prediction.grad_cam_heatmap_b64} alt={`Grad-CAM attribution for research reference class ${prediction.explanation.target_reference_label} on the processed model input`} /><p className="helper-text">Coarse attribution from this model’s gradients. This is not a reviewed lesion annotation.</p></details>}
          {prediction.similar_historical_cases?.length > 0 && <details><summary>Similar synthetic examples</summary><p className="helper-text">Fictional examples for vector-search testing.</p>
            <ul>{prediction.similar_historical_cases.map((item, index) => <li key={item.case_id || index}>{item.case_id} · cosine similarity {item.similarity_score_percent}%</li>)}</ul>
          </details>}
        </div>}
      </div>
    </section>
  )
}
