"""Evaluate externally generated model scores against reviewed annotations.

Usage: python -m experiments.evaluate_reviewed_predictions --manifest manifest.json
  --predictions scores.json --disease breast_cancer --output reports/evaluation.json

Scores: {"model_id":"immutable-model-version", "items":[{"annotation_id":"...",
"revision":1,"image_sha256":"...","probability":0.7}]}.
Supply every reviewed real-image test record for one disease.
The threshold must be fixed before test scores are examined.
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np

from src.annotations import AnnotationInput
from src.evaluation import binary_classification_metrics


def evaluate(manifest, predictions, disease, threshold=0.5, bootstrap_samples=500, seed=42):
    if not predictions.get("model_id") or not isinstance(predictions["model_id"], str):
        raise ValueError("Predictions require an immutable model_id")
    if not 0 <= threshold <= 1 or not 20 <= bootstrap_samples <= 10000:
        raise ValueError("Expected threshold in [0,1] and 20..10000 bootstrap samples")
    rows = []
    patient_splits, image_splits, ids = {}, {}, set()
    image_patients, label_keys = {}, set()
    for raw_row in manifest.get("items", []):
        canonical = AnnotationInput.model_validate({key: raw_row[key] for key in AnnotationInput.model_fields if key in raw_row})
        row = {**canonical.model_dump(), "id": raw_row.get("id"), "revision": raw_row.get("revision")}
        if not isinstance(row["id"], str) or not row["id"].strip() or row["id"] in ids:
            raise ValueError("Manifest annotation IDs must be present and unique")
        if isinstance(row["revision"], bool) or not isinstance(row["revision"], int) or row["revision"] < 1:
            raise ValueError("Manifest records require a positive integer revision")
        rows.append(row)
        ids.add(row["id"])
        for key, assignments in (("patient_id", patient_splits), ("image_sha256", image_splits)):
            identity = row.get(key)
            if identity and assignments.setdefault(identity, row["split"]) != row["split"]:
                raise ValueError(f"Split leakage detected for {key}")
        image = row["image_sha256"]
        if image:
            if image_patients.setdefault(image, row["patient_id"]) != row["patient_id"]:
                raise ValueError("Identical images have conflicting patient identities")
            key = (image, row["disease"])
            if row["review_status"] == "reviewed":
                if key in label_keys:
                    raise ValueError("Duplicate image/disease reference labels must be reconciled before evaluation")
                label_keys.add(key)
    selected = [row for row in rows if row["disease"] == disease and row["split"] == "test"
                and row["review_status"] == "reviewed" and row["source"] != "synthetic"]
    if not selected:
        raise ValueError("No reviewed real-image test records for this disease")
    scores, selected_by_id = {}, {row["id"]: row for row in selected}
    for item in predictions.get("items", []):
        if item["annotation_id"] in scores:
            raise ValueError("Duplicate prediction for an annotation")
        probability = item["probability"]
        if isinstance(probability, bool) or not isinstance(probability, (float, int)):
            raise ValueError("Probabilities must be numeric")
        reference = selected_by_id.get(item["annotation_id"])
        if reference and (item.get("revision") != reference["revision"] or isinstance(item.get("revision"), bool)
                          or item.get("image_sha256") != reference["image_sha256"]):
            raise ValueError("Scores must match the current annotation revision and image SHA-256")
        scores[item["annotation_id"]] = probability
    if set(scores) != {row["id"] for row in selected}:
        raise ValueError("Scores must cover exactly all reviewed real-image test records for this disease")
    y = np.array([row["reference_label"] for row in selected])
    probabilities = np.array([scores[row["id"]] for row in selected], dtype=float)
    metrics = binary_classification_metrics(y, probabilities, threshold)
    patients, sites = defaultdict(list), defaultdict(list)
    for index, row in enumerate(selected):
        patients[row["patient_id"]].append(index)
        sites[row["hospital_id"]].append(index)
    metric_names = ("accuracy", "precision", "recall", "specificity", "f1_score", "auroc", "brier_score")
    values = {key: [] for key in metric_names}
    groups = [np.asarray(indices) for indices in patients.values()]
    rng = np.random.default_rng(seed)
    if len(groups) >= 2:
        for _ in range(bootstrap_samples):
            indices = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
            sample_metrics = binary_classification_metrics(y[indices], probabilities[indices], threshold)
            for key in metric_names:
                value = sample_metrics[key]
                if value is not None and key not in sample_metrics["undefined_metrics"]:
                    values[key].append(value)
    metrics["confidence_intervals"] = {
        "method": "patient-cluster percentile bootstrap", "level": 0.95, "seed": seed,
        "replicates": bootstrap_samples, "patient_count": len(patients),
        "valid_replicates": {key: len(value) for key, value in values.items()},
        **{key: np.quantile(value, [0.025, 0.975]).tolist() if value else None for key, value in values.items()},
    }
    by_hospital = {}
    for site, indices in sites.items():
        site_metrics = binary_classification_metrics(y[indices], probabilities[indices], threshold)
        # Multiple images can belong to one patient; independent-image Wilson
        # intervals would imply unsupported precision for these site summaries.
        site_metrics["confidence_intervals"] = None
        by_hospital[site] = site_metrics
    return {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_id": predictions["model_id"], "disease": disease, "split": "test",
        "data_source": "reviewed_real_image_annotations", "clinical_use_validated": False,
        "patient_count": len(patients), "hospital_count": len(sites), "evaluation": metrics,
        "by_hospital": by_hospital,
        "limitations": [
            "Operator review is not authenticated. Reference labels require independent quality assessment.",
            "Split checks cover only supplied records; model training history and external generalization are not verified.",
            "Choose thresholds and calibration on validation data before examining this test set.",
            "Small patient/site counts can produce unstable estimates; bootstrap intervals do not establish clinical validity.",
            "Overall metrics weight images while resampling patients; site confidence intervals are not computed.",
            "Rare classes can yield few valid bootstrap replicates; inspect the per-metric valid replicate counts.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--disease", choices=["breast_cancer", "tuberculosis", "pneumonia", "melanoma"], required=True)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--bootstrap-samples", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest_bytes, score_bytes = args.manifest.read_bytes(), args.predictions.read_bytes()
        report = evaluate(json.loads(manifest_bytes), json.loads(score_bytes), args.disease,
                          args.threshold, args.bootstrap_samples, args.seed)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    report["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    report["predictions_sha256"] = hashlib.sha256(score_bytes).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Evaluated {report['evaluation']['sample_count']} images from {report['patient_count']} patients: {args.output}")


if __name__ == "__main__":
    main()
