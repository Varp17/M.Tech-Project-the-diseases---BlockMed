"""
End-to-End FastAPI Application & Clinical Decision Support Server
Serves the Interactive Web Dashboard, Diagnostic Inference Gateway,
and Live Blockchain-Orchestrated Federated Learning Simulator.
"""

import os
import sys
import numpy as np
import threading
import hashlib
import io
import json
import re
import uuid
from copy import deepcopy
from functools import wraps
from pathlib import Path
from contextlib import asynccontextmanager
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool
from fastapi import FastAPI, HTTPException, Body, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import Dict, Any, List, Optional, Literal
from pydantic import BaseModel, Field, field_validator, ValidationError

sys.path.insert(0, os.path.abspath("."))

from src.models import NumPyOncologyClassifier
from src.dataset import OncologyHospitalDataset
from src.inference import ClinicalCopilotEngine
from src.image_engine import ConfiguredResearchImageEngine
from src.request_limits import RequestBodyLimitMiddleware
from src.checkpoint import CheckpointManager, atomic_json_write
from src.annotations import router as annotations_router
from src.image_intake import router as intake_router, get_image_intake_store
from src.dataset_governance import router as governance_router, get_governance_store
from src.image_training import router as training_router, get_training_manager
from src.research_insights import router as research_insights_router
from src.training_scheduler import router as scheduler_router, get_training_scheduler
from src.model_evaluation import router as evaluation_router, get_model_evaluator
from src.model_registry import router as registry_router
from src.model_activation import router as activation_router, get_activation_manager
from src.federation import router as federation_router, get_federation_registry
from src.federation.health_monitor import get_federation_health_monitor
from src.auth import AuthenticationMiddleware, auth_enabled, cors_origins, router as auth_router
from src.fhir_client import router as fhir_router
from src.blockchain_client import router as blockchain_router, blockchain_status
from src.local_mirror import mirror_checkpoint
from src.defenses import FLTrustAggregator
from src.validator import DecentralizedValidatorCommittee
from src.unsupervised import UnsupervisedPhenotypeEngine
from src.continuous_trainer import ContinuousTrainingDaemon
from src.attacks import StealthEvasionPoisoningAttack
from src.document_classifier import DocumentClassifierEngine

# ── Pydantic Request Validation Models ───────────────────────────────────────
class PredictRequest(BaseModel):
    features: List[float] = Field(..., description="64-dimensional synthetic research vector; absolute values at most 1e6")
    modality: str = Field(default="oncology", description="Clinical modality")
    disease: Optional[str] = Field(default=None, description="Specific disease key")

    @field_validator("features")
    @classmethod
    def validate_features(cls, v: List[float]) -> List[float]:
        if len(v) != 64:
            raise ValueError(f"Feature vector must have exactly 64 dimensions (received {len(v)})")
        for idx, val in enumerate(v):
            if val is None or not np.isfinite(val) or abs(val) > 1e6:
                raise ValueError(f"Feature at index {idx} must be finite with absolute value at most 1e6 (got {val})")
        return v

class LabReportParseRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=50000, description="Raw OCR or text content of lab report")

class SimulationStepRequest(BaseModel):
    inject_attack: bool = Field(default=False, strict=True, description="Whether to inject Byzantine poisoning attack")
    attack_type: Literal["stealth_evasion", "sign_flip"] = Field(
        default="stealth_evasion",
        description="Byzantine attack vector"
    )

class DaemonStartRequest(BaseModel):
    interval_seconds: int = Field(
        default=1800,
        ge=5,
        le=86400,
        description="Daemon iteration interval in seconds (5 to 86400)"
    )

class SimilarCasesRequest(BaseModel):
    features: List[float] = Field(..., description="64-dimensional synthetic research vector; absolute values at most 1e6")
    modality: str = Field(default="oncology", description="Clinical modality")
    disease: Optional[str] = Field(default=None, description="Specific disease key")
    top_k: int = Field(default=3, ge=1, le=10, description="Number of nearest historical cases to return")

    @field_validator("features")
    @classmethod
    def validate_features(cls, v: List[float]) -> List[float]:
        if len(v) != 64:
            raise ValueError(f"Feature vector must have exactly 64 dimensions (received {len(v)})")
        for idx, val in enumerate(v):
            if val is None or not np.isfinite(val) or abs(val) > 1e6:
                raise ValueError(f"Feature at index {idx} must be finite with absolute value at most 1e6 (got {val})")
        return v

@asynccontextmanager
async def lifespan(application):
    await run_in_threadpool(get_training_scheduler().resume_if_enabled)
    await run_in_threadpool(lambda: get_model_evaluator().attach_engine(research_image_engine))
    await run_in_threadpool(
        lambda: get_activation_manager().attach_engine(research_image_engine, restore_persisted=True)
    )
    await run_in_threadpool(get_federation_health_monitor().start)
    yield
    await run_in_threadpool(get_federation_health_monitor().stop)
    if trainer_daemon:
        await run_in_threadpool(trainer_daemon.stop)
    await run_in_threadpool(get_training_scheduler().stop)


app = FastAPI(
    lifespan=lifespan,
    title="Self-Healing Blockchain Federated Oncology Platform",
    description="Synthetic federated-learning research simulator; not validated for clinical decisions",
    version="2.0.0"
)

# Secure CORS: Support all local hostnames and dev ports safely with credentials
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(AuthenticationMiddleware)
app.include_router(auth_router)


@app.get("/api/health")
def get_liveness():
    """Public process identity for local launcher readiness; no research data."""
    return {"status": "OPERATIONAL", "process_id": os.getpid(),
            "startup_id": os.environ.get("BLOCKMED_STARTUP_ID"), "authentication_enabled": auth_enabled()}

# Thread-safe synchronization lock for model weight mutations & simulation rounds
simulation_lock = threading.RLock()


def synchronized(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with simulation_lock:
            return deepcopy(function(*args, **kwargs))
    return wrapped


CHECKPOINT_ROOT = Path(os.environ.get("BLOCKMED_CHECKPOINT_DIR", str(Path(__file__).resolve().parents[1] / "checkpoints_live" / "durable")))


def open_checkpoint_store(new_run=False):
    pointer = CHECKPOINT_ROOT / "active_run.json"
    if pointer.exists() and not new_run:
        run_id = json.loads(pointer.read_text(encoding="utf-8"))["run_id"]
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("Invalid checkpoint run identifier")
    else:
        run_id = uuid.uuid4().hex
    return CheckpointManager(str(CHECKPOINT_ROOT / run_id))


def activate_checkpoint_store(manager):
    atomic_json_write(CHECKPOINT_ROOT / "active_run.json", {"run_id": Path(manager.checkpoint_dir).name})


def warmup_model(model):
    """Select the bootstrap checkpoint using only committee validation loss."""
    best_weights, best_loss, best_round, stale_rounds = None, float("inf"), 0, 0
    for communication_round in range(1, 41):
        updates = []
        for hospital_id in range(10):
            local = NumPyOncologyClassifier(seed=42 + hospital_id)
            local.set_weights(model.weights)
            X_h, Y_h = dataset.get_hospital_data(hospital_id)
            updates.append(local.train_epoch(X_h, Y_h, epochs=2, batch_size=32))
        model.apply_update({key: np.mean([update[key] for update in updates], axis=0) for key in model.weights})
        validation_loss = float(np.mean([model.compute_loss(model.forward(X_v)[1], Y_v) for X_v, Y_v in val_datasets.values()]))
        if validation_loss < best_loss:
            best_weights = {key: value.copy() for key, value in model.weights.items()}
            best_loss, best_round, stale_rounds = validation_loss, communication_round, 0
        else:
            stale_rounds += 1
        if communication_round >= 8 and stale_rounds >= 8:
            break
    model.set_weights(best_weights)
    return {"selected_round": best_round, "validation_log_loss": best_loss,
            "max_rounds": 40, "executed_rounds": communication_round, "patience": 8,
            "selection_scope": "hospital_validation_sites_6_9", "training_data": "hospital_training_split_only",
            "test_used_for_selection": False, "aggregation": "FedAvg"}


# ── Global State Initialization ───────────────────────────────────────────────
dataset = OncologyHospitalDataset(num_hospitals=10, samples_per_hospital=200, seed=42)
root_X, root_Y = dataset.get_server_root_data()
eval_X, eval_Y = dataset.get_server_evaluation_data()

global_model = NumPyOncologyClassifier(seed=42)
server_root_model = NumPyOncologyClassifier(seed=42)
checkpoint_mgr = open_checkpoint_store()
copilot = ClinicalCopilotEngine(global_model)
research_image_engine = ConfiguredResearchImageEngine.from_environment()
get_model_evaluator().attach_engine(research_image_engine)
get_activation_manager().attach_engine(research_image_engine, restore_persisted=True)
fltrust = FLTrustAggregator()

val_datasets = {i: dataset.get_hospital_validation_data(i) for i in range(6, 10)}
validator_committee = DecentralizedValidatorCommittee(val_datasets, rollback_threshold=0.07)

# Unsupervised Disease Phenotype Clustering (Latent Subtype Discovery)
unsupervised_engine = UnsupervisedPhenotypeEngine(n_clusters=4, seed=42)
all_patient_features = np.vstack([dataset.get_hospital_data(i)[0] for i in range(10)])
unsupervised_summary = unsupervised_engine.fit_kmeans(all_patient_features)

# Restore one durable runtime/model pair before choosing weights.
restored_state = checkpoint_mgr.load_runtime_state(restore_checkpoint_pointer=True)
restored_checkpoint = checkpoint_mgr.rollback_to_latest_verified()
if restored_checkpoint is None:
    bootstrap_metadata = warmup_model(global_model)
    genesis_cp = checkpoint_mgr.save_checkpoint(0, global_model.weights, {"mode": "synthetic_genesis", "bootstrap": bootstrap_metadata})
    checkpoint_mgr.certify_checkpoint(genesis_cp.state_hash)
else:
    global_model.set_weights(restored_checkpoint.state_dict)
    genesis_cp = restored_checkpoint

# Seed validator committee with certified genesis baseline
med_acc, _, _ = validator_committee.evaluate_candidate(global_model.weights)
validator_committee.check_rollback_trigger(med_acc)


# Forward declare trainer daemon (will bind execute_simulation_step below)
trainer_daemon: Optional[ContinuousTrainingDaemon] = None

# Simulation state
sim_state: Dict[str, Any] = {
    "current_round": genesis_cp.round_num + 1,
    "total_hospitals": 10,
    "active_hospitals": 10,
    "byzantine_nodes": [0, 1, 2],  # Centers 0, 1, 2 are compromised
    "attack_type": "sign_flip",
    "attack_active": False,
    "latest_accuracy": round(float(global_model.evaluate(eval_X, eval_Y)["accuracy"]) * 100, 2),
    "latest_f1": float(global_model.evaluate(eval_X, eval_Y)["f1_score"]),
    "cumulative_slashed_eth": 0.0,
    "quarantined_hospitals": [],
    "quarantine_until": {},
    "recent_events": [
        {"round": genesis_cp.round_num, "type": "RESTORED" if restored_checkpoint else "GENESIS", "text": "Local synthetic checkpoint verified: " + genesis_cp.state_hash[:16]}
    ],
    "backprop_telemetry": None,
    "bootstrap": checkpoint_mgr.history[checkpoint_mgr.get_lineage(genesis_cp.state_hash)[-1]].metadata.get("bootstrap")
}
if restored_state:
    sim_state.update(restored_state)
    validator_committee.ema_acc = sim_state.pop("validator_ema", validator_committee.ema_acc)
    saved_hist = sim_state.pop("validator_metric_history", None)
    if isinstance(saved_hist, list):
        validator_committee.metric_history = saved_hist


def persist_runtime():
    checkpoint_mgr.save_runtime_state({**sim_state, "validator_ema": validator_committee.ema_acc,
                                       "validator_metric_history": validator_committee.metric_history})


persist_runtime()
activate_checkpoint_store(checkpoint_mgr)


# ── API Endpoints ─────────────────────────────────────────────────────────────

@app.get("/api/status")
@synchronized
def get_system_status() -> Dict[str, Any]:
    registry = blockchain_status()
    evaluation = global_model.evaluate(eval_X, eval_Y)
    active_checkpoint = checkpoint_mgr.rollback_to_latest_verified()
    if active_checkpoint is None:
        raise HTTPException(status_code=503, detail="No verified checkpoint available")
    return {
        "model_state_hash": active_checkpoint.state_hash, "model_round": active_checkpoint.round_num,
        "status": "OPERATIONAL", "process_id": os.getpid(), "startup_id": os.environ.get("BLOCKMED_STARTUP_ID"),
        "mode": "research_simulation", "data_source": "synthetic",
        "clinical_use_validated": False, "blockchain_connected": registry["connected"],
        "registry": registry,
        "blockchain_connection_scope": "Local synthetic audit mirror" if os.getenv("BLOCKMED_LOCAL_MIRROR") == "1" else "Read only",
        "image_model": research_image_engine.status(), "evaluation_engine": get_model_evaluator().status(), "model_activation": get_activation_manager().health(), "federation": get_federation_registry().status_summary(), "image_intake": get_governance_store().health_summary(), "image_training": get_training_manager().summary(), "scheduler": get_training_scheduler().status(), "bootstrap": sim_state.get("bootstrap"),
        "authentication_enabled": auth_enabled(), "checkpoint_persistence": "local_atomic_files",
        "evaluation_scope": "held_out_synthetic_test", "evaluation_samples": len(eval_Y),
        "evaluation": evaluation, "checkpoint_recovery_errors": len(checkpoint_mgr.recovery_errors),
        "system_title": "BlockMed Synthetic Federated Learning Research",
        "current_round": sim_state["current_round"],
        "diagnostic_accuracy_percent": round(float(evaluation["accuracy"]) * 100, 2),
        "f1_score": round(float(evaluation["f1_score"]), 3),
        "precision": evaluation["precision"], "recall": evaluation["recall"],
        "total_hospitals": sim_state["total_hospitals"], "active_hospitals": sim_state["active_hospitals"],
        "quarantined_count": len(sim_state["quarantined_hospitals"]),
        "cumulative_slashed_stake_eth": sim_state["cumulative_slashed_eth"],
        "attack_mode": sim_state["attack_type"] if sim_state["attack_active"] else "None (Honest Epoch)",
        "latest_certified_hash": checkpoint_mgr.latest_verified_hash[:18] + "...",
        "recent_events": sim_state["recent_events"][-8:], "backprop_telemetry": sim_state.get("backprop_telemetry"),
        "daemon": trainer_daemon.get_status() if trainer_daemon else {"daemon_active": False}
    }


@app.get("/api/diseases")
def get_finalized_diseases() -> Dict[str, Any]:
    """Returns the official 4 finalized clinical disease modalities for Indian Community Healthcare AI."""
    return {
        "total_diseases": len(dataset.disease_catalog),
        "catalog": dataset.disease_catalog,
        "disease_list": [
            {"key": k, **v} for k, v in dataset.disease_catalog.items()
        ]
    }

@app.get("/api/samples")
def get_preset_samples() -> Dict[str, Any]:
    """Returns curated multi-modal clinical benchmark profiles across Indian priority disease modalities."""
    rng = np.random.RandomState(101)
    true_hyp = dataset.true_hyperplane

    # 1. Breast Oncology Vectors
    benign_breast = rng.randn(64) * 0.6 - 0.55 * true_hyp
    malignant_breast = rng.randn(64) * 0.6 + 0.65 * true_hyp
    borderline_breast = rng.randn(64) * 0.4 + 0.12 * true_hyp

    # 2. Pulmonary Tuberculosis Vectors (CXR)
    pulmonary_tb = rng.randn(64) * 0.5 + 0.70 * true_hyp
    pulmonary_miliary_tb = rng.randn(64) * 0.5 + 0.60 * true_hyp

    # 3. Bacterial Lobar Pneumonia Vectors (CXR)
    pulmonary_pneumonia = rng.randn(64) * 0.5 + 0.50 * true_hyp
    pulmonary_normal = rng.randn(64) * 0.6 - 0.60 * true_hyp

    # 4. Cutaneous Melanoma Vectors (Dermoscopy)
    dermal_melanoma = rng.randn(64) * 0.5 + 0.75 * true_hyp
    dermal_benign_nevus = rng.randn(64) * 0.5 - 0.50 * true_hyp

    return {
        "samples": [
            {
                "id": "sample_onc_01",
                "modality": "oncology",
                "disease": "breast_cancer",
                "label": "Case #4092: Benign Fibroadenoma (Breast)",
                "description": "28-year-old female, well-circumscribed mobile breast nodule. Regular oval nuclei.",
                "features": benign_breast.tolist(),
                "modality_title": "Histopathology (H&E 40x)"
            },
            {
                "id": "sample_onc_02",
                "modality": "oncology",
                "disease": "breast_cancer",
                "label": "Case #8814: Infiltrating Ductal Carcinoma (Breast)",
                "description": "54-year-old female, irregular mass with microcalcifications. High nuclear pleomorphism.",
                "features": malignant_breast.tolist(),
                "modality_title": "Histopathology (H&E 40x)"
            },
            {
                "id": "sample_onc_03",
                "modality": "oncology",
                "disease": "breast_cancer",
                "label": "Case #6220: Atypical Ductal Hyperplasia (Breast)",
                "description": "46-year-old female, borderline micro-lesion with focal epithelial proliferation.",
                "features": borderline_breast.tolist(),
                "modality_title": "Histopathology (H&E 40x)"
            },
            {
                "id": "sample_pulm_01",
                "modality": "pulmonary",
                "disease": "tuberculosis",
                "label": "Case #TB-901: Pulmonary Tuberculosis (Chest X-Ray)",
                "description": "41-year-old male, chronic productive cough, hemoptysis, right upper lobe apical cavity.",
                "features": pulmonary_tb.tolist(),
                "modality_title": "Radiography (CXR PA View)"
            },
            {
                "id": "sample_pulm_02",
                "modality": "pulmonary",
                "disease": "pneumonia",
                "label": "Case #PN-442: Bacterial Lobar Pneumonia (Chest X-Ray)",
                "description": "63-year-old female, high-grade fever, leukocytosis, dense right middle lobe consolidation.",
                "features": pulmonary_pneumonia.tolist(),
                "modality_title": "Radiography (CXR PA View)"
            },
            {
                "id": "sample_pulm_03",
                "modality": "pulmonary",
                "disease": "pneumonia",
                "label": "Case #CXR-101: Normal Clear Lung Fields (Chest X-Ray)",
                "description": "35-year-old male, routine pre-employment health screening, clear costophrenic angles.",
                "features": pulmonary_normal.tolist(),
                "modality_title": "Radiography (CXR PA View)"
            },
            {
                "id": "sample_derm_01",
                "modality": "dermatology",
                "disease": "melanoma",
                "label": "Case #MEL-331: Superficial Spreading Melanoma (Dermatology)",
                "description": "49-year-old male, asymmetrical pigmented lesion on back, irregular notched borders.",
                "features": dermal_melanoma.tolist(),
                "modality_title": "Dermoscopy Photo"
            },
            {
                "id": "sample_derm_02",
                "modality": "dermatology",
                "disease": "melanoma",
                "label": "Case #MEL-112: Benign Dysplastic Nevus (Dermatology)",
                "description": "39-year-old female, pigmented skin macule, uniform pigmentation, sharp borders.",
                "features": dermal_benign_nevus.tolist(),
                "modality_title": "Dermoscopy Photo"
            }
        ]
    }

MODALITY_DISEASES = {"oncology": {"breast_cancer"}, "pulmonary": {"tuberculosis", "pneumonia"}, "dermatology": {"melanoma"}}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000


def validate_context(modality, disease):
    if modality not in MODALITY_DISEASES:
        raise HTTPException(status_code=400, detail="Unsupported modality")
    if disease is not None and disease not in MODALITY_DISEASES[modality]:
        raise HTTPException(status_code=400, detail="Disease does not match the selected modality")


async def read_upload(file):
    try:
        if file.size is not None and file.size > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MiB upload limit")
        chunks, size = [], 0
        while chunk := await file.read(65536):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File exceeds the 10 MiB upload limit")
            chunks.append(chunk)
        if not size:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        return b"".join(chunks)
    finally:
        await file.close()


def validate_image(content):
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(status_code=415, detail="Supported image formats: JPEG, PNG, WebP")
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Image exceeds the 16 megapixel limit")
            image.verify()
    except Image.DecompressionBombError:
        raise HTTPException(status_code=413, detail="Image dimensions exceed the decode limit")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=400, detail="File is not a decodable image")


@app.post("/api/predict")
@synchronized
def predict_biopsy(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    try:
        request = PredictRequest.model_validate(payload)
    except ValidationError as error:
        raise HTTPException(status_code=400, detail=f"Validation error: {error}")
    validate_context(request.modality, request.disease)
    features = np.array(request.features, dtype=np.float32)
    report = copilot.predict_biopsy_features(features, modality=request.modality, disease=request.disease)
    report["grad_cam_heatmap_b64"] = None
    active_checkpoint = checkpoint_mgr.rollback_to_latest_verified()
    if active_checkpoint is None:
        raise HTTPException(status_code=503, detail="No verified checkpoint available")
    report["model_state_hash"] = active_checkpoint.state_hash
    report["model_round"] = active_checkpoint.round_num
    report.setdefault("provenance", {}).update({"model_state_hash": active_checkpoint.state_hash,
                                               "model_round": active_checkpoint.round_num})
    return report


@app.post("/api/predict-image")
async def predict_uploaded_image(file: UploadFile = File(...), modality: str = Form("oncology"),
                                 disease: Optional[str] = Form(None)) -> Dict[str, Any]:
    validate_context(modality, disease)
    content = await read_upload(file)

    def analyze():
        validate_image(content)
        try:
            report = copilot.predict_image_bytes(content, modality=modality, disease=disease)
        except (UnidentifiedImageError, OSError, ValueError):
            raise HTTPException(status_code=400, detail="Could not decode the uploaded image")
        report.setdefault("image_metadata", {})["sha256"] = hashlib.sha256(content).hexdigest()
        scored = research_image_engine.apply(content, report, modality=modality, disease=disease)
        act_status = get_activation_manager().status(disease=disease or "pneumonia")
        served_model_id = scored.get("provenance", {}).get("model_id")
        registry_matches = bool(served_model_id and act_status.get("active_model_id") == served_model_id)
        scored["intake_persisted"] = False
        scored["training_eligible"] = False
        scored["intake_scope"] = "inference_only"
        scored.setdefault("provenance", {}).update({
            "intake_persisted": False,
            "training_eligible": False,
            "intake_scope": "inference_only",
            "registry_version_id": act_status.get("active_version_id") if registry_matches else None,
            "activation_timestamp": act_status.get("activated_at") if registry_matches else None,
            "registry_identity_matches_prediction": registry_matches,
            "identity_consistent": act_status.get("identity_consistent"),
        })
        return scored

    return await run_in_threadpool(analyze)


@app.post("/api/similar-cases")
@synchronized
def get_similar_cases(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """
    Retrieves the nearest fictional research examples using cosine similarity.
    """
    try:
        req = SimilarCasesRequest.model_validate(payload)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Validation error: {e}")

    validate_context(req.modality, req.disease)
    feat_arr = np.array(req.features, dtype=np.float32)
    similar_cases = copilot.find_similar_cases(
        feat_arr,
        modality=req.modality,
        disease=req.disease,
        top_k=req.top_k
    )
    return {
        "success": True,
        "query_modality": req.modality,
        "query_disease": req.disease,
        "matched_cases_count": len(similar_cases),
        "similar_cases": similar_cases
    }

@app.post("/api/classify-document-type")
async def classify_uploaded_document(file: UploadFile = File(...)) -> Dict[str, Any]:
    filename, content_type = file.filename or "", file.content_type or ""
    content = await read_upload(file)
    if content.startswith(b"%PDF") or "pdf" in content_type or filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="PDF text extraction is unavailable; upload UTF-8 report text")

    def classify():
        if "text" in content_type or filename.lower().endswith(".txt"):
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                raise HTTPException(status_code=400, detail="Report text must use UTF-8 encoding")
            if not 3 <= len(text) <= 50000:
                raise HTTPException(status_code=400, detail="Report text must contain 3 to 50000 characters")
            result = DocumentClassifierEngine.parse_lab_report_text(text)
        else:
            validate_image(content)
            try:
                result = DocumentClassifierEngine.classify_image_bytes(content, filename=filename)
            except (UnidentifiedImageError, OSError, ValueError):
                raise HTTPException(status_code=400, detail="Could not decode the uploaded image")
        return {"success": True, "filename": filename, "classification": result,
                "sha256": hashlib.sha256(content).hexdigest()}

    return await run_in_threadpool(classify)


@app.post("/api/parse-lab-report")
def parse_lab_report_endpoint(payload: LabReportParseRequest) -> Dict[str, Any]:
    """Extracts biomarkers, inflammatory indicators, and critical values from lab text."""
    parsed = DocumentClassifierEngine.parse_lab_report_text(payload.text)
    return {
        "success": True,
        "parsed_report": parsed
    }

@app.post("/api/simulate-step")
def execute_simulation_step(payload: SimulationStepRequest = Body(default=SimulationStepRequest())) -> Dict[str, Any]:
    """Measure a real aggregation round on synthetic data; attacks do not force a rollback."""
    if isinstance(payload, dict):
        try:
            payload = SimulationStepRequest.model_validate(payload)
        except ValidationError as error:
            raise HTTPException(status_code=400, detail=f"Invalid simulation request: {error}")
    inject_attack, attack_type = payload.inject_attack, payload.attack_type

    with simulation_lock:
        sim_state["attack_active"] = inject_attack
        sim_state["attack_type"] = attack_type if inject_attack else "None (Honest Epoch)"
        r = sim_state["current_round"]
        cooldowns = sim_state.setdefault("quarantine_until", {})
        sim_state["quarantined_hospitals"] = [hospital_id for hospital_id in sim_state["quarantined_hospitals"]
                                                if cooldowns.get(str(hospital_id), r) > r]

        # 1. Server reference update for trust bootstrapping
        server_root_model.set_weights(global_model.weights)
        g0 = server_root_model.train_epoch(root_X, root_Y, epochs=2, batch_size=32)

        # 2. Hospital local training with backpropagation metrics
        client_updates = []
        hospital_backprops = []
        total_loss_red = 0.0
        total_grad_norm = 0.0
        active_hosp_count = 0
        participant_ids = []

        stealth_attacker = StealthEvasionPoisoningAttack(alignment_factor=0.6, poison_intensity=2.2)

        for h_id in range(sim_state["total_hospitals"]):
            if h_id in sim_state["quarantined_hospitals"]:
                continue  # quarantined node skipped

            X_h, Y_h = dataset.get_hospital_data(h_id)
            temp_c = NumPyOncologyClassifier(seed=42 + h_id)
            temp_c.weights = {k: v.copy() for k, v in global_model.weights.items()}

            delta, metrics = temp_c.train_epoch(X_h, Y_h, epochs=2, batch_size=32, return_metrics=True)
            assert isinstance(delta, dict) and isinstance(metrics, dict)
            assert isinstance(g0, dict)

            # Inject attack if active and node is in byzantine list
            if inject_attack and h_id in sim_state["byzantine_nodes"]:
                if attack_type == "stealth_evasion":
                    delta = stealth_attacker.craft_poisoned_update(delta, g0)
                else:
                    delta = {k: -2.0 * v for k, v in delta.items()}  # Sign-flipping attack

            participant_ids.append(h_id)
            client_updates.append(delta)
            hospital_backprops.append({
                "hospital_id": h_id,
                "center_number": h_id + 1,
                "loss_initial": metrics["loss_initial"],
                "loss_final": metrics["loss_final"],
                "loss_reduction_percent": metrics["loss_reduction_percent"],
                "gradient_l2_norm": metrics["gradient_l2_norm"],
                "backprop_steps": metrics["backprop_steps"]
            })
            total_loss_red += metrics["loss_reduction_percent"]
            total_grad_norm += metrics["gradient_l2_norm"]
            active_hosp_count += 1

        avg_loss_red = round(total_loss_red / max(1, active_hosp_count), 2)
        avg_grad_norm = round(total_grad_norm / max(1, active_hosp_count), 5)

        # 3. FLTrust trust bootstrapping
        assert isinstance(g0, dict)
        aggregated_update, trust_scores = fltrust.aggregate(client_updates, g0)

        candidate_weights = {k: global_model.weights[k] + aggregated_update[k] for k in global_model.weights}

        # 4. Committee Evaluation on independent validation sets
        med_acc, med_f1, med_loss = validator_committee.evaluate_candidate(candidate_weights)
        baseline_accuracy = validator_committee.ema_acc
        should_rollback, reason = validator_committee.check_rollback_trigger(med_acc)

        event_record = {}
        cp = None
        if should_rollback:
            # Revert to last certified checkpoint
            clean_cp = checkpoint_mgr.rollback_to_latest_verified()
            if clean_cp:
                global_model.set_weights(clean_cp.state_dict)

            if clean_cp is None:
                raise HTTPException(status_code=503, detail="No verified checkpoint is available for rollback")
            offending = []
            for index, (hospital_id, update) in enumerate(zip(participant_ids, client_updates)):
                individual = {key: global_model.weights[key] + update[key] for key in global_model.weights}
                individual_acc, _, _ = validator_committee.evaluate_candidate(individual)
                # Non-IID local updates can look poor in isolation. Attribute a
                # simulated penalty only if removing that update measurably
                # rescues the actual aggregated candidate as well.
                remaining = [item for position, item in enumerate(client_updates) if position != index]
                if not remaining:
                    continue
                alternate_update, _ = fltrust.aggregate(remaining, g0)
                alternate = {key: global_model.weights[key] + alternate_update[key] for key in global_model.weights}
                alternate_acc, _, _ = validator_committee.evaluate_candidate(alternate)
                individually_harmful = individual_acc < validator_committee.absolute_floor or (baseline_accuracy is not None and baseline_accuracy - individual_acc > validator_committee.rollback_threshold)
                if individually_harmful and alternate_acc - med_acc > validator_committee.rollback_threshold:
                    offending.append(hospital_id)
            newly_quarantined = [hospital_id for hospital_id in offending if hospital_id not in sim_state["quarantined_hospitals"]]
            sim_state["quarantined_hospitals"].extend(newly_quarantined)
            for hospital_id in newly_quarantined:
                cooldowns[str(hospital_id)] = r + 4
            penalty = 40.0 * len(newly_quarantined)
            sim_state["cumulative_slashed_eth"] += penalty

            event_record = {
                "round": r,
                "type": "ROLLBACK",
                "text": f"Round {r}: [AUTONOMOUS STATE ROLLBACK EXECUTED] {reason}. Reverted to Round {clean_cp.round_num}. Simulated penalty {penalty:.0f} units; implicated nodes: {offending}."
            }
        else:
            # Commit checkpoint
            global_model.weights = candidate_weights
            cp = checkpoint_mgr.save_checkpoint(r, global_model.weights, {"acc": med_acc})
            checkpoint_mgr.certify_checkpoint(cp.state_hash)

            event_record = {
                "round": r,
                "type": "CERTIFIED",
                "text": f"Round {r}: Local synthetic checkpoint verified (SHA-256: {cp.state_hash[:12]}..., Acc: {med_acc*100:.1f}%)"
            }

        sim_state["recent_events"].append(event_record)
        sim_state["current_round"] += 1
        sim_state["active_hospitals"] = sim_state["total_hospitals"] - len(sim_state["quarantined_hospitals"])

        eval_m = global_model.evaluate(eval_X, eval_Y)
        sim_state["latest_accuracy"] = round(float(eval_m["accuracy"]) * 100, 2)
        sim_state["latest_f1"] = round(float(eval_m["f1_score"]), 3)

        _, root_preds = global_model.forward(root_X)
        root_loss = round(float(global_model.compute_loss(root_preds, root_Y)), 4)

        telemetry = {
            "round": r,
            "global_loss": root_loss,
            "average_loss_reduction_percent": avg_loss_red,
            "average_gradient_l2_norm": avg_grad_norm,
            "optimization_quality_index": None,
            "backprop_steps": sum(item["backprop_steps"] for item in hospital_backprops),
            "hospital_backprops": hospital_backprops
        }
        sim_state["backprop_telemetry"] = telemetry
        if not should_rollback and cp is not None and os.getenv("BLOCKMED_LOCAL_MIRROR") == "1":
            persist_runtime()
            scores = [round(global_model.evaluate(x, y)["accuracy"] * 10000)
                      for x, y in val_datasets.values()]
            receipt = mirror_checkpoint(cp.state_hash, scores)
            event_record["registry"] = receipt
            event_record["text"] += " | Local EVM: " + receipt["status"]
        persist_runtime()

        return {
            "mode": "research_simulation", "candidate_validation_accuracy": med_acc,
            "trust_scores": [{"hospital_id": h, "score": float(score)} for h, score in zip(participant_ids, trust_scores)],
            "round_completed": r,
            "rollback_executed": should_rollback,
            "reason": reason,
            "current_accuracy": sim_state["latest_accuracy"],
            "current_f1": sim_state["latest_f1"],
            "quarantined_hospitals": list(sim_state["quarantined_hospitals"]),
            "cumulative_slashed_eth": sim_state["cumulative_slashed_eth"],
            "latest_event": event_record,
            "backprop_telemetry": telemetry
        }

# Bind 24/7 Continuous Training Daemon
trainer_daemon = ContinuousTrainingDaemon(
    step_callback=lambda attack: execute_simulation_step(SimulationStepRequest(inject_attack=attack)),
    interval_seconds=1800  # 30 minutes
)

@app.get("/api/unsupervised/clusters")
def get_unsupervised_clusters() -> Dict[str, Any]:
    """Returns unsupervised K-Means disease phenotypes discovered from patient cohorts."""
    return unsupervised_summary

@app.post("/api/daemon/start")
def start_continuous_learning_daemon(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Starts the 24/7 background learning daemon with custom interval (default 30 mins / 1800s, min 5s, max 86400s)."""
    try:
        interval = DaemonStartRequest.model_validate(payload).interval_seconds
    except ValidationError as error:
        raise HTTPException(status_code=400, detail=f"Invalid interval configuration: {error}")
    if trainer_daemon is None:
        raise HTTPException(status_code=503, detail="Continuous training daemon is not initialized")
    return trainer_daemon.start(interval_seconds=interval)

@app.post("/api/daemon/stop")
def stop_continuous_learning_daemon() -> Dict[str, Any]:
    """Pauses the 24/7 background continuous learning loop."""
    if trainer_daemon is None:
        raise HTTPException(status_code=503, detail="Continuous training daemon is not initialized")
    return trainer_daemon.stop()

@app.get("/api/daemon/status")
def get_continuous_daemon_status() -> Dict[str, Any]:
    """Returns telemetry of the autonomous 24/7 training daemon."""
    if trainer_daemon is None:
        return {"daemon_active": False}
    return trainer_daemon.get_status()

@app.post("/api/reset")
def reset_simulation() -> Dict[str, Any]:
    """Begin a fresh synthetic experiment, retaining earlier run files for audit."""
    global global_model, server_root_model, checkpoint_mgr, sim_state, validator_committee
    if trainer_daemon is None:
        raise HTTPException(status_code=503, detail="Continuous training daemon is not initialized")
    stopped = trainer_daemon.stop()
    if stopped["status"] == "STOPPING":
        raise HTTPException(status_code=409, detail="Training is finishing; reset again after it stops")
    with simulation_lock:
        model = NumPyOncologyClassifier(seed=42)
        bootstrap_metadata = warmup_model(model)
        manager = open_checkpoint_store(new_run=True)
        committee = DecentralizedValidatorCommittee(val_datasets, rollback_threshold=0.07)
        checkpoint = manager.save_checkpoint(0, model.weights, {"mode": "synthetic_genesis", "bootstrap": bootstrap_metadata})
        manager.certify_checkpoint(checkpoint.state_hash)
        median_accuracy, _, _ = committee.evaluate_candidate(model.weights)
        committee.check_rollback_trigger(median_accuracy)
        evaluation = model.evaluate(eval_X, eval_Y)
        state = {
            "current_round": 1, "total_hospitals": 10, "active_hospitals": 10,
            "byzantine_nodes": [0, 1, 2], "attack_type": "sign_flip", "attack_active": False,
            "latest_accuracy": round(float(evaluation["accuracy"]) * 100, 2),
            "latest_f1": round(float(evaluation["f1_score"]), 3),
            "cumulative_slashed_eth": 0.0, "quarantined_hospitals": [], "quarantine_until": {},
            "recent_events": [{"round": 0, "type": "GENESIS", "text": "Fresh local synthetic experiment: " + checkpoint.state_hash[:16]}],
            "backprop_telemetry": None, "bootstrap": bootstrap_metadata}
        manager.save_runtime_state({**state, "validator_ema": committee.ema_acc,
                                    "validator_metric_history": committee.metric_history})
        # Switch the active pointer only after all new run files are durable.
        activate_checkpoint_store(manager)
        global_model, checkpoint_mgr, validator_committee, sim_state = model, manager, committee, state
        server_root_model = NumPyOncologyClassifier(seed=42)
        copilot.model = global_model
        return {"success": True, "message": "Started a new synthetic experiment.", "state": deepcopy(sim_state)}


@app.get("/api/hospitals")
@synchronized
def get_hospitals_metadata() -> Dict[str, Any]:
    """Returns rich metadata and real-time state for all 10 consortium hospital centers."""
    scanners = [
        "Hamamatsu NanoZoomer S360MD", "Aperio AT2 DX", "Philips IntelliSite Ultra Fast",
        "Roche VENTANA DP 200", "3DHistech PANNORAMIC 1000", "Leica Biosystems Aperio GT 450",
        "Hamamatsu NanoZoomer S210", "Olympus VS200 Research", "Philips Ultra Fast II", "Sakura Tissue-Tek SmartConnect"
    ]
    locations = [
        "Tata Memorial Hospital, Mumbai", "AIIMS, New Delhi", "Apollo Cancer Centre, Chennai",
        "Manipal Hospital, Bangalore", "Ruby Hall Clinic, Pune", "Max Super Speciality, Delhi",
        "Fortis Memorial, Gurugram", "Kokilaben Dhirubhai Ambani, Mumbai", "CMC Vellore", "Kidwai Memorial, Bangalore"
    ]
    hospitals = []
    for i in range(10):
        is_byz = (i in sim_state["byzantine_nodes"])
        is_quar = (i in sim_state["quarantined_hospitals"])
        hospitals.append({
            "id": i,
            "center_number": i + 1,
            "name": locations[i],
            "scanner": scanners[i],
            "staked_eth": 40.0 if not is_quar else 0.0,
            "role": "Validator Committee" if i >= 6 else "Federated Client Node",
            "is_byzantine": is_byz,
            "is_quarantined": is_quar,
            "status": "QUARANTINED" if is_quar else ("BYZANTINE (Compromised)" if is_byz and sim_state["attack_active"] else "ACTIVE & HONEST")
        })
    return {"total": 10, "hospitals": hospitals, "simulated": True, "institution_affiliation_verified": False}

@app.get("/api/audit-export")
@synchronized
def export_audit_log() -> Dict[str, Any]:
    """Exports full cryptographic blockchain audit trail for clinical thesis defense."""
    return {
        "title": "Local Synthetic Experiment Audit",
        "mode": "research_simulation", "blockchain_connected": blockchain_status()["connected"],
        "timestamp": sim_state.get("current_round"),
        "total_rounds": sim_state["current_round"] - 1,
        "certified_checkpoints": checkpoint_mgr.verified_history,
        "cumulative_slashed_eth": sim_state["cumulative_slashed_eth"],
        "quarantined_centers": sim_state["quarantined_hospitals"],
        "event_ledger": sim_state["recent_events"]
    }

@app.get("/api/crm/patients")
def get_crm_patients() -> Dict[str, Any]:
    """Illustrative records only; no patient registry or identity gateway is connected."""
    conditions = ["Breast research example", "Pulmonary research example", "Skin research example", "Follow-up research example"]
    patients = [{"id": f"SYNTHETIC-{index + 1:03d}", "abha_id": "NOT_CONNECTED", "name": f"Synthetic patient {index + 1}",
                 "age": 40 + index, "gender": "Unspecified", "hospital": f"Simulated site {index + 1}",
                 "condition": condition, "synthetic": True,
                 "consent_artifact": {"consent_id": f"EXAMPLE-{index + 1}", "status": "SIMULATED_ONLY",
                                      "purpose": "RESEARCH_INTERFACE_EXAMPLE", "standards_compliance": []},
                 "timeline": [{"date": "2026-01-01", "event": "Illustrative record created", "type": "EXAMPLE"}]}
                for index, condition in enumerate(conditions)]
    return {"total": len(patients), "patients": patients, "synthetic": True, "registry_connected": False}


@app.get("/api/network/topology")
@synchronized
def get_network_topology() -> Dict[str, Any]:
    """Returns consortium network mesh topology, mTLS status, and RBAC matrix."""
    nodes = []
    locations = [
        "Tata Memorial Hospital, Mumbai", "AIIMS, New Delhi", "Apollo Hospitals, Chennai",
        "Fortis Healthcare, Gurugram", "CMC, Vellore", "PGIMER, Chandigarh",
        "Manipal Hospital, Bengaluru", "Ruby Hall Clinic, Pune", "Max Super Speciality, Delhi",
        "Amrita Institute, Kochi"
    ]
    for i, loc in enumerate(locations):
        is_quar = i in sim_state["quarantined_hospitals"]
        nodes.append({
            "node_id": f"NODE-IND-{i+1:02d}",
            "hospital": loc,
            "ip_address": f"10.240.{i+1}.10",
            "latency_ms": 14 + (i * 3) % 22,
            "mtls_status": "NOT_CONFIGURED",
            "cert_expiry": None,
            "abha_gateway": "NOT_CONNECTED",
            "role": "Validator Committee" if i >= 6 else "Federated Client Worker",
            "quarantined": is_quar
        })
    
    rbac_roles = [
        {"role": "Administrator (admin)", "auth": "Local session + CSRF + Designation (IMPLEMENTED)", "enforced": True, "permissions": ["Manage Accounts & Designations", "Approve Hospitals & Models", "Export Audit & Trigger Rollback"]},
        {"role": "Reviewer / Radiologist (reviewer)", "auth": "Local session + CSRF + Designation (IMPLEMENTED)", "enforced": True, "permissions": ["Review Submitted Requests", "Assign Reference Labels", "No Self-Approval"]},
        {"role": "Researcher (researcher)", "auth": "Local session + CSRF + Designation (IMPLEMENTED)", "enforced": True, "permissions": ["Run Research Inference", "Submit Images to Intake", "Draft Annotations & Simulation"]},
        {"role": "Viewer / Student (viewer)", "auth": "Local session + Read-Only RBAC (IMPLEMENTED)", "enforced": True, "permissions": ["Read Workspace & Dashboards", "Inspect Evaluation Metrics", "No Write or Approval Actions"]},
        {"role": "Federation Node (site-a / b / c)", "auth": "Windows DPAPI + X-Node-Token (IMPLEMENTED)", "enforced": True, "permissions": ["Authenticated Heartbeat", "Drift-Gated Checkpoint Recovery", "Hospital-Private DPAPI Vault"]},
        {"role": "Patient (Citizen) / ABHA Portal", "auth": "PROPOSED (Phase 2+ — Not Implemented)", "enforced": False, "permissions": ["Upload Personal Photo", "View Own AI Report", "Grant/Revoke Consent"]},
    ]
    
    return {
        "consortium_name": "Indian National Cancer Federated Learning Grid",
        "active_mesh_protocol": "In-process simulation + 3 local OS-process nodes", "synthetic": True, "authentication_enabled": auth_enabled(), "mtls_enabled": False,
        "consensus_algorithm": "FLTrust Dynamic Bootstrapping + Drift-Aware Validation-Gated Recovery",
        "total_nodes": len(nodes),
        "online_nodes": len([n for n in nodes if not n["quarantined"]]),
        "quarantined_nodes": len([n for n in nodes if n["quarantined"]]),
        "nodes": nodes,
        "rbac_matrix": rbac_roles
    }


# ── DermaMNIST 7-class skin lesion research engine ──
from src.derma_engine import DermaResearchEngine

derma_engine = DermaResearchEngine()


@app.get("/api/derma-model/status")
def get_derma_model_status():
    return derma_engine.status()


@app.post("/api/predict-derma")
async def predict_derma_image(file: UploadFile = File(...)):
    if not derma_engine.available:
        raise HTTPException(status_code=503, detail=derma_engine.load_error or "DermaMNIST model unavailable.")
    contents = await file.read()
    if not contents or len(contents) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image must be non-empty and at most 10 MiB.")
    try:
        return derma_engine.predict_bytes(contents)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image or prediction error: {exc}")


# ── Serve the current React dashboard only ──
app.include_router(annotations_router)
app.include_router(intake_router)
app.include_router(governance_router)
app.include_router(training_router)
app.include_router(research_insights_router)
app.include_router(scheduler_router)
app.include_router(evaluation_router)
app.include_router(registry_router)
app.include_router(activation_router)
app.include_router(federation_router)
app.include_router(fhir_router)
app.include_router(blockchain_router)

FRONTEND_DIST = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")

if os.path.exists(os.path.join(FRONTEND_DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")

@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    # 1. Prioritize React build
    react_index = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.exists(react_index):
        with open(react_index, "r", encoding="utf-8") as f:
            return f.read()

    return HTMLResponse(
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>BlockMed dashboard build required</title>"
        "<h1>BlockMed research dashboard build required</h1>"
        "<p>Run <code>python start.py</code> from the project folder to build and launch the dashboard.</p>"
        "<p>The research API is available. <a href='/docs'>Open API documentation</a>.</p></html>",
        status_code=503)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.server:app", host=os.environ.get("BLOCKMED_HOST", "127.0.0.1"), port=8000, reload=True)
