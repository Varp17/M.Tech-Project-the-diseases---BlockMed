"""Read-only research reporting from saved public artifacts and training jobs."""
from functools import lru_cache
from pathlib import Path
from io import BytesIO
import base64
import json
import os
import time
from threading import Lock

import numpy as np
from PIL import Image
from fastapi import APIRouter, HTTPException, Query

from src.image_training import get_training_manager
from src.image_intake import get_image_intake_store

ROOT = Path(__file__).resolve().parents[1]
DATASETS = {
    "pneumoniamnist": {
        "path": "data/public_benchmarks/pneumoniamnist/pneumoniamnist.npz",
        "artifact": "pneumonia-public-v2",
        "labels": ["Normal", "Pneumonia"],
    },
    "dermamnist": {
        "path": "data/public/dermamnist.npz",
        "artifact": "dermamnist-v1",
        "labels": ["akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"],
    },
}
router = APIRouter(prefix="/api/research", tags=["research reporting"])
_sample_lock = Lock()
_last_sample = None


def process_usage():
    """Sample this server process, including in-process training threads."""
    global _last_sample
    with _sample_lock:
        now, cpu = time.monotonic(), time.process_time()
        percent = None
        if _last_sample and now > _last_sample[0]:
            percent = round(100 * (cpu - _last_sample[1]) / (now - _last_sample[0]), 1)
        _last_sample = (now, cpu)
    return {"process_cpu_percent": percent, "logical_cpus": os.cpu_count(),
            "gpu_utilization_percent": None, "scope": "server process; 100% equals one logical CPU"}


def read_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=2)
def load_public_dataset(key: str):
    path = ROOT / DATASETS[key]["path"]
    if not path.is_file():
        raise FileNotFoundError(path)
    with np.load(path, allow_pickle=False) as archive:
        return {f"{split}_{kind}": archive[f"{split}_{kind}"]
                for split in ("train", "val", "test") for kind in ("images", "labels")}


def public_images(key: str, split: str, offset: int, limit: int):
    if key not in DATASETS or split not in ("train", "val", "test"):
        raise HTTPException(400, "Unknown dataset or split")
    try:
        data = load_public_dataset(key)
    except (OSError, KeyError, ValueError):
        raise HTTPException(404, "Public dataset is unavailable") from None
    images, labels = data[f"{split}_images"], data[f"{split}_labels"]
    items = []
    for index in range(offset, min(offset + limit, len(images))):
        label = int(np.asarray(labels[index]).reshape(-1)[0])
        buf = BytesIO()
        Image.fromarray(images[index].astype("uint8")).save(buf, format="PNG")
        items.append({"index": index, "label": DATASETS[key]["labels"][label]
                      if 0 <= label < len(DATASETS[key]["labels"]) else str(label),
                      "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")})
    return {"dataset": key, "split": split, "total": len(images), "items": items,
            "source": "Original public dataset split; exact training membership may differ after deduplication."}


@router.get("/public-images")
def get_public_images(dataset: str = "dermamnist", split: str = "train",
                      offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=1000)):
    return public_images(dataset, split, offset, limit)


@router.get("/insights")
def research_insights():
    models = []
    for key, spec in DATASETS.items():
        folder = ROOT / "artifacts" / spec["artifact"]
        evaluation = read_json(folder / "evaluation.json")
        audit = read_json(folder / "split_audit.json")
        if audit is None and evaluation:
            audit = evaluation.get("split_audit")
        models.append({"dataset": key, "artifact": spec["artifact"],
                       "evaluation": evaluation, "split_audit": audit,
                       "available": evaluation is not None})
    fields = ("id", "disease", "status", "snapshot_id", "candidate_model_id", "created_at",
              "started_at", "completed_at", "current_epoch", "total_epochs", "history",
              "elapsed_seconds", "resource_usage", "metrics", "failure_reason")
    jobs = [{field: job.get(field) for field in fields}
            for job in get_training_manager().list_jobs(limit=200)["items"]]
    return {"models": models, "jobs": jobs, "job_limit": 200,
            "intake": get_image_intake_store().summary(), "usage": process_usage(),
            "generated_note": "Saved benchmark results and recorded training jobs. Research only."}
