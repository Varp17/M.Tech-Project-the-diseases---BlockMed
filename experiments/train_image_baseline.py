"""Train a bounded CPU research image baseline on existing reviewed splits.

python -m experiments.train_image_baseline --manifest annotations.json
  --image-map image_map.json --disease breast_cancer --output artifacts/model-v1

Image map JSON: {"annotation-id": {"path":"images/slide.png", "revision":1,
"image_sha256":"64-hex-digest"}}. Paths are relative to the map file. Every
reviewed real-image record for the selected disease must be mapped. Existing
train/validation/test assignments are preserved; patients/images cannot cross
splits. No downloaded weights, synthetic clinical labels or performance promises.
"""
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from src.annotations import AnnotationInput
from src.evaluation import binary_classification_metrics
from src.image_model import (DISEASES, MAX_IMAGE_BYTES, build_image_model,
                             preprocess_image_bytes, write_image_bundle)


def _canonical_rows(manifest):
    rows, ids, patient_splits, image_assignments, image_diseases = [], set(), {}, {}, set()
    for raw in manifest.get("items", []):
        fields = {key: raw[key] for key in AnnotationInput.model_fields if key in raw}
        row = AnnotationInput.model_validate(fields).model_dump()
        row.update(id=raw.get("id"), revision=raw.get("revision"))
        if not isinstance(row["id"], str) or not row["id"].strip() or row["id"] in ids:
            raise ValueError("Annotation IDs must be nonempty and unique")
        if isinstance(row["revision"], bool) or not isinstance(row["revision"], int) or row["revision"] < 1:
            raise ValueError("Every annotation requires a positive integer revision")
        ids.add(row["id"])
        if patient_splits.setdefault(row["patient_id"], row["split"]) != row["split"]:
            raise ValueError("Patient split leakage detected")
        image = row["image_sha256"]
        if image:
            if image_assignments.setdefault(image, (row["split"], row["patient_id"])) != (row["split"], row["patient_id"]):
                raise ValueError("Image split leakage or conflicting patient assignment")
            if row["review_status"] == "reviewed":
                identity = (image, row["disease"])
                if identity in image_diseases:
                    raise ValueError("Duplicate image/disease labels require reconciliation")
                image_diseases.add(identity)
        rows.append(row)
    return rows


def prepare_training_records(manifest, image_map, disease, image_base_dir=".", *, fixture_only=False):
    """Validate provenance and hashes without inventing or repartitioning labels."""
    if disease not in DISEASES:
        raise ValueError("Unsupported disease")
    if bool(manifest.get("fixture_only")) != bool(fixture_only):
        raise ValueError("Fixture manifests require explicit fixture-only training")
    rows = _canonical_rows(manifest)
    selected = [row for row in rows if row["disease"] == disease and row["review_status"] == "reviewed"
                and ((row["source"] == "synthetic") if fixture_only else (row["source"] != "synthetic"))]
    if not selected:
        raise ValueError("No reviewed real-image training records (or explicitly marked fixtures) for this disease")
    if not isinstance(image_map, dict) or set(image_map) != {row["id"] for row in selected}:
        raise ValueError("Image map must cover exactly all selected reviewed annotations")
    split_records = {name: [] for name in ("train", "validation", "test")}
    base = Path(image_base_dir).resolve()
    for row in selected:
        binding = image_map[row["id"]]
        if not isinstance(binding, dict) or not isinstance(binding.get("path"), str):
            raise ValueError("Each image mapping requires path, revision and image_sha256")
        if (isinstance(binding.get("revision"), bool) or binding.get("revision") != row["revision"]
                or not row["image_sha256"] or binding.get("image_sha256") != row["image_sha256"]):
            raise ValueError("Image mapping must match the annotation revision and image SHA-256")
        path = (base / binding["path"]).resolve()
        if not path.is_file() or path.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError("Mapped image is missing or exceeds the processing size limit")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != row["image_sha256"]:
            raise ValueError("Mapped file SHA-256 does not match its annotation")
        preprocess_image_bytes(content)  # Decode/quality-of-input check, not learned normalization.
        split_records[row["split"]].append({**row, "path": path})
    for split, records in split_records.items():
        if {row["reference_label"] for row in records} != {0, 1}:
            raise ValueError(f"The official {split} split must contain reviewed examples of both binary classes")
        if len({row["patient_id"] for row in records}) < 2:
            raise ValueError(f"The {split} split requires at least two distinct patient identifiers")
    return rows, split_records


def _read_verified(record):
    content = record["path"].read_bytes()
    if hashlib.sha256(content).hexdigest() != record["image_sha256"]:
        raise ValueError("An image changed after input verification; training was stopped")
    return preprocess_image_bytes(content)


def select_validation_threshold(labels, probabilities):
    """Maximum validation F1, with deterministic ties, in O(n log n)."""
    labels, probabilities = np.asarray(labels), np.asarray(probabilities)
    order = np.argsort(probabilities, kind="stable")
    sorted_scores, sorted_labels = probabilities[order], labels[order]
    candidates = np.unique(np.r_[0.5, sorted_scores])
    positions = np.searchsorted(sorted_scores, candidates, side="left")
    positive_prefix = np.r_[0, np.cumsum(sorted_labels)]
    tp = positive_prefix[-1] - positive_prefix[positions]
    fp = len(labels) - positions - tp
    fn = positive_prefix[-1] - tp
    denominators = 2 * tp + fp + fn
    f1 = np.divide(2 * tp, denominators, out=np.zeros_like(tp, dtype=float), where=denominators > 0)
    chosen = np.lexsort((candidates, -np.abs(candidates - 0.5), f1))[-1]
    return float(candidates[chosen])


def train_from_manifest(manifest, image_map, disease, output_dir, *, image_base_dir=".",
                        epochs=10, batch_size=8, seed=42, learning_rate=0.001,
                        threshold=0.5, threshold_policy="fixed", bootstrap_samples=500,
                        fixture_only=False):
    """Fit only train images, select the checkpoint/optional threshold on validation.

    Test labels/scores never select parameters. A fixture-only path exists for
    unit tests; its bundles cannot be activated by the application's loader.
    """
    if Path(output_dir).exists():
        raise ValueError("Output directory already exists; choose a new model version")
    if (isinstance(epochs, bool) or not isinstance(epochs, int) or not 1 <= epochs <= 200
            or isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 128
            or not np.isfinite(learning_rate) or not 0 < learning_rate <= 0.1
            or isinstance(threshold, bool) or not np.isfinite(threshold) or not 0 <= threshold <= 1
            or threshold_policy not in {"fixed", "validation_f1"} or not 20 <= bootstrap_samples <= 10000):
        raise ValueError("Invalid bounded training configuration")
    canonical, splits = prepare_training_records(manifest, image_map, disease, image_base_dir, fixture_only=fixture_only)
    import torch
    from torch.utils.data import DataLoader, Dataset

    class Images(Dataset):
        def __init__(self, rows):
            self.rows = rows
        def __len__(self):
            return len(self.rows)
        def __getitem__(self, index):
            row = self.rows[index]
            return torch.from_numpy(_read_verified(row)), torch.tensor([row["reference_label"]], dtype=torch.float32)

    def probabilities(model, records):
        loader = DataLoader(Images(records), batch_size=batch_size, shuffle=False, num_workers=0)
        result = []
        model.eval()
        with torch.inference_mode():
            for images, _ in loader:
                logits = model(images)
                if not torch.isfinite(logits).all():
                    raise ValueError("Model produced nonfinite validation/test scores")
                result.extend(torch.sigmoid(logits).reshape(-1).tolist())
        return np.asarray(result)

    started = perf_counter()
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(min(previous_threads, 2))
    try:
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            model = build_image_model()
            generator = torch.Generator().manual_seed(seed)
            loader = DataLoader(Images(splits["train"]), batch_size=batch_size, shuffle=True,
                                generator=generator, num_workers=0)
            labels = [row["reference_label"] for row in splits["train"]]
            positive_weight = labels.count(0) / labels.count(1)
            loss_function = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor([positive_weight]))
            optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
            best_loss, best_state, best_epoch, history = float("inf"), None, None, []
            validation_labels = [row["reference_label"] for row in splits["validation"]]
            for epoch in range(epochs):
                model.train()
                total_loss = 0.0
                for images, targets in loader:
                    optimizer.zero_grad(set_to_none=True)
                    loss = loss_function(model(images), targets)
                    if not torch.isfinite(loss):
                        raise ValueError("Nonfinite training loss; no bundle was exported")
                    loss.backward()
                    optimizer.step()
                    total_loss += float(loss.detach()) * len(images)
                scores = probabilities(model, splits["validation"])
                validation_metrics = binary_classification_metrics(validation_labels, scores)
                validation_loss = validation_metrics["log_loss"]
                history.append({"epoch": epoch + 1, "training_weighted_log_loss": total_loss / len(labels),
                                "validation_log_loss": validation_loss})
                if validation_loss < best_loss:
                    best_loss, best_epoch = validation_loss, epoch + 1
                    best_state = {key: tensor.detach().cpu().clone() for key, tensor in model.state_dict().items()}
            model.load_state_dict(best_state)
            validation_scores = probabilities(model, splits["validation"])
            if threshold_policy == "validation_f1":
                threshold = select_validation_threshold(validation_labels, validation_scores)
            # Only after model and threshold are locked do we score the test set.
            test_scores = probabilities(model, splits["test"])
    finally:
        torch.set_num_threads(previous_threads)
    split_summary = {name: {"images": len(records), "patients": len({r["patient_id"] for r in records}),
                            "positive": sum(r["reference_label"] for r in records),
                            "negative": sum(1 - r["reference_label"] for r in records)}
                     for name, records in splits.items()}
    metadata = {
        "data_source": "synthetic_test_fixture" if fixture_only else "reviewed_real_image_annotations",
        "annotation_manifest_sha256": hashlib.sha256(json.dumps(manifest, sort_keys=True, allow_nan=False).encode()).hexdigest(),
        "split_counts": split_summary, "seed": seed, "epochs_requested": epochs, "selected_epoch": best_epoch,
        "batch_size": batch_size, "learning_rate": learning_rate, "device": "cpu",
        "checkpoint_selection": "minimum_validation_log_loss", "threshold_policy": threshold_policy,
        "positive_class_weight_from_training": positive_weight, "history": history,
        "pretrained_weights": False, "reviewer_authenticated": False,
        "limitations": "Research baseline only; annotation quality, external validity and clinical use are not established.",
    }
    model_manifest = write_image_bundle(output_dir, best_state, disease=disease, threshold=threshold,
                                         training_metadata=metadata, fixture_only=fixture_only)
    predictions = {"model_id": model_manifest["model_id"], "items": [
        {"annotation_id": row["id"], "revision": row["revision"], "image_sha256": row["image_sha256"],
         "probability": float(score)} for row, score in zip(splits["test"], test_scores)]}
    if fixture_only:
        evaluation = {"data_source": "synthetic_test_fixture", "fixture_only": True, "clinical_use_validated": False,
                      "evaluation": binary_classification_metrics([r["reference_label"] for r in splits["test"]], test_scores, threshold),
                      "purpose": "Software execution check only; not a real-image performance estimate."}
    else:
        from experiments.evaluate_reviewed_predictions import evaluate
        evaluation = evaluate({"items": canonical}, predictions, disease, threshold, bootstrap_samples, seed)
    evaluation["training_duration_seconds"] = round(perf_counter() - started, 4)
    output = Path(output_dir)
    (output / "test_predictions.json").write_text(json.dumps(predictions, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output / "evaluation.json").write_text(json.dumps(evaluation, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return {"model_manifest": model_manifest, "evaluation": evaluation, "output_dir": str(output.resolve())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--image-map", type=Path, required=True)
    parser.add_argument("--disease", choices=sorted(DISEASES), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--threshold-policy", choices=["fixed", "validation_f1"], default="fixed")
    parser.add_argument("--bootstrap-samples", type=int, default=500)
    parser.add_argument("--fixture-only", action="store_true", help="Software-test artifacts; application activation is forbidden")
    args = parser.parse_args()
    try:
        result = train_from_manifest(json.loads(args.manifest.read_text(encoding="utf-8")),
                                     json.loads(args.image_map.read_text(encoding="utf-8")), args.disease, args.output,
                                     image_base_dir=args.image_map.resolve().parent, epochs=args.epochs,
                                     batch_size=args.batch_size, seed=args.seed, learning_rate=args.learning_rate,
                                     threshold=args.threshold, threshold_policy=args.threshold_policy,
                                     bootstrap_samples=args.bootstrap_samples, fixture_only=args.fixture_only)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(f"Research-only image baseline exported: {result['output_dir']}")
    print("No clinical validity is claimed. Inspect the saved held-out evaluation and provenance before research use.")


if __name__ == "__main__":
    main()
