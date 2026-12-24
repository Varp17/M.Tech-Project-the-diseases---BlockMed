import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Flag, UploadCloud } from "lucide-react";
import { createLatestRequest, requestJson } from "../api";

const DISEASE_OPTIONS = [
  { id: "pneumonia", label: "Pneumonia (Chest X-Ray · 2 classes)", ready: true },
  { id: "skin_lesion", label: "Skin Lesion (Dermatoscopy · 7 sub-classes)", ready: true },
  { id: "breast_cancer", label: "Breast Cancer (Phase 2 — Not trained yet)", ready: false },
];

const DISEASE_INFO = {
  "RESEARCH CLASS 0": {
    fullName: "Normal Chest Radiograph (No Pneumonia Detected)",
    category: "Benign / Clear Baseline",
    description: "Lung fields appear relatively clear without strong benchmark patterns of airspace consolidation or opacity.",
  },
  "RESEARCH CLASS 1": {
    fullName: "Pneumonia (Lung Parenchymal Infection Pattern)",
    category: "Abnormal / Needs Review",
    description: "Benchmark chest X-ray pattern associated with lung opacity or consolidation. This model cannot determine bacterial vs. viral etiology or clinical stage.",
  },
  akiec: {
    fullName: "Actinic Keratoses and Intraepithelial Carcinoma (Bowen's Disease)",
    category: "Pre-malignant / Early Intraepithelial",
    description: "Rough, scaly skin lesion caused by chronic sun exposure; can progress to squamous cell carcinoma if untreated.",
  },
  bcc: {
    fullName: "Basal Cell Carcinoma",
    category: "Malignant (Slow-Growing)",
    description: "Common form of skin cancer arising from basal cells; typically slow-growing and rarely metastasizes.",
  },
  bkl: {
    fullName: "Benign Keratosis-like Lesions",
    category: "Benign",
    description: "Non-cancerous pigmented lesions including seborrheic keratoses, solar lentigines, and lichen-planus-like keratoses.",
  },
  df: {
    fullName: "Dermatofibroma",
    category: "Benign",
    description: "Common benign fibrous skin nodule, often firm and small on the lower legs.",
  },
  mel: {
    fullName: "Melanoma",
    category: "Malignant (High Priority)",
    description: "Serious form of skin cancer developing in melanocytes; early clinical evaluation by a dermatologist is essential.",
  },
  nv: {
    fullName: "Melanocytic Nevi (Common Mole)",
    category: "Benign",
    description: "Benign proliferation of melanocytes appearing as a regular pigmented mole.",
  },
  vasc: {
    fullName: "Vascular Lesions",
    category: "Benign (Usually)",
    description: "Lesions involving blood vessels such as cherry angiomas, angiokeratomas, or pyogenic granulomas.",
  },
};

const cardStyle = {
  background: "#ffffff",
  border: "1px solid #e2e8f0",
  borderRadius: "14px",
  padding: "1.25rem",
  boxShadow: "0 1px 3px rgba(15,23,42,0.05)",
  marginTop: "1rem",
};

export default function UnifiedAnalyze({ onSendToIntake }) {
  const [disease, setDisease] = useState("skin_lesion");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [triageNote, setTriageNote] = useState(null);
  const [requests] = useState(createLatestRequest);

  useEffect(() => {
    return () => {
      requests.cancel();
    };
  }, [requests]);

  useEffect(() => {
    return () => {
      if (preview) URL.revokeObjectURL(preview);
    };
  }, [preview]);

  const selectedMeta = DISEASE_OPTIONS.find((d) => d.id === disease);

  const handleFile = (e) => {
    requests.cancel();
    setLoading(false);
    const next = e.target.files?.[0] || null;
    setResult(null);
    setError(null);
    setTriageNote(null);
    if (preview) URL.revokeObjectURL(preview);
    if (next && !["image/png", "image/jpeg", "image/webp"].includes(next.type)) {
      setFile(null);
      setPreview(null);
      setError("Unsupported file type. Please choose a JPEG, PNG, or WebP image.");
      return;
    }
    if (next && next.size > 10 * 1024 * 1024) {
      setFile(null);
      setPreview(null);
      setError("File is too large (max 10 MiB). Please choose a smaller image.");
      return;
    }
    setFile(next);
    setPreview(next ? URL.createObjectURL(next) : null);
  };

  const handleReset = () => {
    requests.cancel();
    setLoading(false);
    if (preview) URL.revokeObjectURL(preview);
    setFile(null);
    setPreview(null);
    setResult(null);
    setError(null);
    setTriageNote(null);
  };

  const handleAnalyze = async () => {
    if (!selectedMeta?.ready) {
      setError("Model not trained yet for this disease (planned for Phase 2).");
      return;
    }
    if (!file) {
      setError("Please select an image first.");
      return;
    }
    setLoading(true);
    setError(null);
    setResult(null);
    setTriageNote(null);
    const form = new FormData();
    form.append("file", file);
    if (disease === "pneumonia") {
      form.append("disease", "pneumonia");
      form.append("modality", "pulmonary");
    }
    const endpoint = disease === "skin_lesion" ? "/api/predict-derma" : "/api/predict-image";
    const outcome = await requests.run((signal) => requestJson(endpoint, { method: "POST", body: form, signal }));
    if (!outcome) return;
    setLoading(false);
    if (outcome.error) {
      setError(outcome.error.message || "Prediction failed.");
      return;
    }
    setResult(outcome.data);
  };

  return (
    <section style={cardStyle}>
      <div style={{ marginBottom: "1rem" }}>
        <h2 style={{ fontSize: "1.1rem", fontWeight: 700, color: "#0f172a", margin: 0 }}>Analyze Medical Image</h2>
        <p style={{ fontSize: "0.82rem", color: "#64748b", margin: "0.25rem 0 0" }}>
          Research-only AI triage. Upload an image, choose the imaging task, and route it to dataset review or weekly manual inspection.
        </p>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "1.25rem" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <label style={{ display: "flex", flexDirection: "column", gap: "0.35rem", fontSize: "0.82rem", fontWeight: 600, color: "#334155" }}>
            Imaging Task / Disease
            <select
              value={disease}
              onChange={(e) => {
                requests.cancel();
                setLoading(false);
                setDisease(e.target.value);
                setResult(null);
                setError(null);
                setTriageNote(null);
              }}
              style={{ padding: "0.55rem 0.75rem", borderRadius: "8px", border: "1px solid #cbd5e1", fontSize: "0.85rem", background: "#fff", color: "#0f172a" }}
            >
              {DISEASE_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>{opt.label}</option>
              ))}
            </select>
          </label>

          {!selectedMeta?.ready && (
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start", background: "#fffbeb", border: "1px solid #fde68a", borderRadius: "10px", padding: "0.75rem", fontSize: "0.8rem", color: "#92400e" }}>
              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: "2px" }} />
              <span>No trained model is installed for breast cancer yet (Phase 2). You can still route images for manual review.</span>
            </div>
          )}

          <label style={{ display: "flex", flexDirection: "column", gap: "0.35rem", fontSize: "0.82rem", fontWeight: 600, color: "#334155" }}>
            Upload Image (JPEG / PNG / WebP)
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={handleFile}
              style={{ padding: "0.5rem", borderRadius: "8px", border: "1px dashed #cbd5e1", background: "#f8fafc", fontSize: "0.82rem" }}
            />
          </label>

          {preview && (
            <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: "10px", padding: "0.5rem", textAlign: "center" }}>
              <img src={preview} alt="Selected preview" style={{ maxHeight: "190px", borderRadius: "6px", objectFit: "contain" }} />
            </div>
          )}

          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={handleAnalyze}
              disabled={loading || !file || !selectedMeta?.ready}
              className="btn btn-primary"
              style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: "0.45rem", width: "fit-content", padding: "0.6rem 1.1rem", borderRadius: "8px", fontWeight: 600 }}
            >
              <UploadCloud size={16} />
              {loading ? "Analyzing..." : "Analyze Image"}
            </button>
            {(file || result || error) && (
              <button
                type="button"
                onClick={handleReset}
                style={{ padding: "0.6rem 0.95rem", borderRadius: "8px", border: "1px solid #cbd5e1", background: "#fff", color: "#334155", fontSize: "0.82rem", fontWeight: 600, cursor: "pointer" }}
              >
                Clear
              </button>
            )}
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {error && (
            <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#b91c1c", borderRadius: "10px", padding: "0.75rem", fontSize: "0.82rem" }}>
              {error}
            </div>
          )}
          {triageNote && (
            <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", background: "#ecfdf5", border: "1px solid #a7f3d0", color: "#065f46", borderRadius: "10px", padding: "0.75rem", fontSize: "0.82rem" }}>
              <CheckCircle2 size={16} />
              <span>{triageNote}</span>
            </div>
          )}
          {!result && !error && (
            <div style={{ border: "1px dashed #cbd5e1", background: "#f8fafc", borderRadius: "12px", padding: "2rem 1rem", textAlign: "center", color: "#64748b", fontSize: "0.84rem" }}>
              Select a disease and image, then click <strong>Analyze Image</strong> to view research predictions.
            </div>
          )}
          {result && (
            <div style={{ border: "1px solid #e2e8f0", borderRadius: "12px", padding: "1rem", background: "#f8fafc", display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.5rem" }}>
                <div>
                  <div style={{ fontSize: "0.7rem", textTransform: "uppercase", letterSpacing: "0.05em", color: "#64748b", fontWeight: 700 }}>Research Prediction</div>
                  <div style={{ fontSize: "1.1rem", fontWeight: 700, color: "#0f172a", marginTop: "0.15rem" }}>
                    {(() => {
                      const rawKey = result.predicted_class || result.prediction || result.label || "";
                      return DISEASE_INFO[rawKey]?.fullName || result.predicted_label || result.prediction || result.label || "Completed";
                    })()}
                  </div>
                </div>
                <span style={{ background: "#fef3c7", color: "#92400e", border: "1px solid #fde68a", padding: "0.2rem 0.55rem", borderRadius: "999px", fontSize: "0.7rem", fontWeight: 700 }}>
                  Research Only
                </span>
              </div>

              {(() => {
                const rawKey = result.predicted_class || result.prediction || result.label || "";
                const info = DISEASE_INFO[rawKey];
                if (!info) return null;
                return (
                  <div style={{ borderRadius: "8px", border: "1px solid #bfdbfe", background: "#eff6ff", padding: "0.7rem 0.85rem", fontSize: "0.79rem", color: "#1e3a8a", lineHeight: 1.45 }}>
                    <div style={{ fontWeight: 700 }}>{info.fullName}</div>
                    <div style={{ fontSize: "0.72rem", fontWeight: 600, color: "#1d4ed8", margin: "0.15rem 0 0.25rem" }}>Category: {info.category}</div>
                    <div>{info.description}</div>
                    <div style={{ fontSize: "0.71rem", color: "#475569", marginTop: "0.3rem" }}>
                      Note: Image classifiers do not assign clinical TNM stages. Confirm with a qualified clinician.
                    </div>
                  </div>
                );
              })()}

              {result.abstained && result.abstention_reason && (
                <div style={{ fontSize: "0.8rem", color: "#92400e", background: "#fffbeb", border: "1px solid #fde68a", borderRadius: "8px", padding: "0.55rem 0.7rem" }}>
                  {result.abstention_reason}
                </div>
              )}

              {typeof result.confidence === "number" && (
                <div style={{ fontSize: "0.85rem", color: "#334155" }}>
                  Confidence: <strong>{(result.confidence * 100).toFixed(1)}%</strong>
                </div>
              )}
              {typeof result.confidence !== "number" && typeof result.confidence_percent === "number" && (
                <div style={{ fontSize: "0.85rem", color: "#334155" }}>
                  Confidence: <strong>{result.confidence_percent.toFixed(1)}%</strong>
                </div>
              )}

              {typeof result.confidence !== "number" && typeof result.confidence_percent !== "number" && typeof result.research_model_probability_percent === "number" && (
                <div style={{ fontSize: "0.85rem", color: "#334155" }}>
                  Research Score (Uncalibrated): <strong>{result.research_model_probability_percent.toFixed(1)}%</strong>
                </div>
              )}

              {(() => {
                let probs = result.probabilities && typeof result.probabilities === "object" ? result.probabilities : null;
                if (!probs && typeof result.research_model_probability_percent === "number" && Number.isFinite(result.research_model_probability_percent)) {
                  const p1 = Math.max(0, Math.min(1, result.research_model_probability_percent / 100));
                  probs = { "Pneumonia (Class 1)": p1, "Normal (Class 0)": 1 - p1 };
                } else if (!probs && typeof result.score === "number" && Number.isFinite(result.score)) {
                  const p1 = Math.max(0, Math.min(1, result.score));
                  probs = { "Pneumonia (Class 1)": p1, "Normal (Class 0)": 1 - p1 };
                } else if (!probs && typeof result.probability === "number" && Number.isFinite(result.probability)) {
                  const p1 = Math.max(0, Math.min(1, result.probability));
                  probs = { "Pneumonia (Class 1)": p1, "Normal (Class 0)": 1 - p1 };
                }
                if (!probs) return null;
                return (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem", borderTop: "1px solid #e2e8f0", paddingTop: "0.75rem" }}>
                    <div style={{ fontSize: "0.78rem", fontWeight: 600, color: "#334155" }}>Sub-Class Probabilities</div>
                    {Object.entries(probs)
                      .sort((a, b) => b[1] - a[1])
                      .map(([cls, prob]) => {
                        const info = DISEASE_INFO[cls];
                        const isHighRisk = ["mel", "bcc", "akiec"].includes(cls) || cls === "Pneumonia (Class 1)";
                        return (
                          <div key={cls}>
                            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.76rem", color: "#475569", marginBottom: "2px" }}>
                              <span>
                                <span style={{ fontFamily: "monospace", fontWeight: 600 }}>{cls}</span>
                                {info ? ` — ${info.fullName}` : ""}
                                {isHighRisk && <span style={{ marginLeft: "0.35rem", fontSize: "0.66rem", fontWeight: 700, color: "#b45309", background: "#fef3c7", padding: "0.05rem 0.35rem", borderRadius: "999px" }}>High-Risk</span>}
                              </span>
                              <span>{(prob * 100).toFixed(1)}%</span>
                            </div>
                            <div style={{ height: "6px", background: "#e2e8f0", borderRadius: "999px", overflow: "hidden" }}>
                              <div style={{ height: "100%", background: isHighRisk ? "#dc2626" : "#1a73e8", borderRadius: "999px", width: `${Math.max(1, Math.round(prob * 100))}%` }} />
                            </div>
                          </div>
                        );
                      })}
                  </div>
                );
              })()}

              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", borderTop: "1px solid #e2e8f0", paddingTop: "0.75rem" }}>
                <button
                  type="button"
                  onClick={() => onSendToIntake && onSendToIntake()}
                  style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", padding: "0.5rem 0.85rem", borderRadius: "8px", border: "none", background: "#059669", color: "#fff", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer" }}
                >
                  <UploadCloud size={14} /> Send to Dataset Review
                </button>
                <button
                  type="button"
                  onClick={() => setTriageNote("Flagged for weekly manual inspection (excluded from automatic training).")}
                  style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", padding: "0.5rem 0.85rem", borderRadius: "8px", border: "1px solid #fcd34d", background: "#fffbeb", color: "#92400e", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer" }}
                >
                  <Flag size={14} /> Flag for Weekly Report
                </button>
              </div>

              <details style={{ borderTop: "1px solid #e2e8f0", paddingTop: "0.65rem", fontSize: "0.78rem", color: "#475569" }}>
                <summary style={{ cursor: "pointer", fontWeight: 600, color: "#334155" }}>How this model works</summary>
                <div style={{ marginTop: "0.5rem", display: "grid", gap: "0.25rem", lineHeight: 1.5 }}>
                  <div><strong>Model ID / Version:</strong> <span style={{ fontFamily: "monospace" }}>{result.model_id || result.model_version || "Unavailable"}</span></div>
                  <div><strong>Modality:</strong> {result.modality || "Unknown"}</div>
                  <div><strong>Status:</strong> {result.abstained ? `Abstained (${result.abstention_reason || "no reason provided"})` : "Completed"}</div>
                  <div><strong>Note:</strong> {result.note || result.explanation_reason || "No additional model metadata returned."}</div>
                  <div><strong>Clinical Use:</strong> {result.clinical_use === true ? "Validated" : "Research-only (not clinically validated)"}</div>
                </div>
              </details>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
