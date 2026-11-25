"""Train a research baseline on verified, deduplicated PneumoniaMNIST images.

The official image splits contain repeated source cases across train/validation.
Remove every training source case seen in a holdout and exact within-split
duplicates. Source case IDs are grouping proxies, not verified patient IDs.
This is a modified public benchmark, not clinical validation.
"""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from time import perf_counter
import urllib.request

import numpy as np
from PIL import Image

from experiments.train_image_baseline import select_validation_threshold
from src.evaluation import binary_classification_metrics
from src.image_model import (PUBLIC_PNEUMONIA_PREPROCESSING, ResearchImageModel,
                             SPATIAL_ARCHITECTURE, ARCHITECTURE,
                             build_image_model, preprocess_image_bytes, write_image_bundle)

DATA_URL = "https://zenodo.org/records/10519652/files/pneumoniamnist.npz?download=1"
DATA_MD5 = "28209eda62fecd6e6a2d98b1501bb15f"
DATA_SHA256 = "e1792d3f03751cb101e99f19a63b3c1941436c988665f47853417b05be250cd8"
MAPPING_URL = "https://drive.google.com/uc?export=download&id=1rEWcZGhxmnF_v49JHKXGXjAnaLeUzbwe"
MAPPING_SHA256 = "e9c154017bcb8a84645d1e01eb077a6ebb2c6b1f44c16fe2bc43b9ef41c4a64b"
SPLITS = {"train": 4708, "val": 524, "test": 624}


def _download(path, url, digest, limit):
    if path.exists():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(limit + 1)
        if len(data) > limit or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Public dataset content does not match the pinned official distribution")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if len(data) > limit or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Cached public dataset checksum mismatch")
    return data


def clean_split_indices(arrays, mapping):
    """Audit labels/source cases and remove training leakage without repartitioning."""
    identities, hashes, labels_by_hash = {}, {}, {}
    for split in SPLITS:
        images, labels = arrays[split + "_images"], arrays[split + "_labels"].reshape(-1)
        if images.dtype != np.uint8 or images.ndim != 3 or images.shape[1:] != (28, 28) or len(images) != len(labels):
            raise ValueError("Expected matching uint8 28x28 images and binary labels")
        if not np.all(np.isin(labels, [0, 1])):
            raise ValueError("Expected binary reference labels")
        identities[split], hashes[split] = [], []
        for index, (image, label) in enumerate(zip(images, labels)):
            source = mapping.get((split, index))
            match = re.fullmatch(r"(BACTERIA|VIRUS|NORMAL)-(\d+)-(\d+)", source or "")
            if not match or int(match[1] != "NORMAL") != int(label):
                raise ValueError("Source mapping is missing or inconsistent with a reference label")
            identities[split].append(match[2])
            digest = hashlib.sha256(image.tobytes()).hexdigest()
            if digest in labels_by_hash and labels_by_hash[digest] != int(label):
                raise ValueError("Identical images have contradictory reference labels")
            labels_by_hash[digest] = int(label)
            hashes[split].append(digest)
    if set(identities["val"]) & set(identities["test"]) or set(hashes["val"]) & set(hashes["test"]):
        raise ValueError("Validation/test overlap requires an independently specified split")
    heldout_cases = set(identities["val"]) | set(identities["test"])
    heldout_hashes = set(hashes["val"]) | set(hashes["test"])
    selected, audit = {}, {"patient_identity_verified": False, "source_case_grouping": "middle token of official image_id; unverified patient proxy"}
    audit["original_source_case_overlap"] = {a + "_" + b: len(set(identities[a]) & set(identities[b]))
                                               for a, b in (("train", "val"), ("train", "test"), ("val", "test"))}
    audit["original_exact_image_overlap"] = {a + "_" + b: len(set(hashes[a]) & set(hashes[b]))
                                              for a, b in (("train", "val"), ("train", "test"), ("val", "test"))}
    audit["splits"] = {}
    for split in SPLITS:
        seen, indices = set(), []
        removed_holdout, removed_duplicate = 0, 0
        for index, digest in enumerate(hashes[split]):
            if split == "train" and (identities[split][index] in heldout_cases or digest in heldout_hashes):
                removed_holdout += 1
                continue
            if digest in seen:
                removed_duplicate += 1
                continue
            seen.add(digest)
            indices.append(index)
        selected[split] = np.asarray(indices, dtype=int)
        labels = arrays[split + "_labels"].reshape(-1)[indices]
        if set(labels.tolist()) != {0, 1}:
            raise ValueError("Each cleaned split must contain both classes")
        audit["splits"][split] = {"original_images": len(hashes[split]), "images": len(indices),
                                  "positive": int(labels.sum()), "negative": int(len(labels) - labels.sum()),
                                  "source_cases": len({identities[split][i] for i in indices}),
                                  "removed_for_holdout_case_or_hash": removed_holdout, "removed_exact_duplicates": removed_duplicate}
    return selected, audit


def load_public_data(directory):
    directory = Path(directory)
    raw = _download(directory / "pneumoniamnist.npz", DATA_URL, DATA_SHA256, 8 * 1024 * 1024)
    if hashlib.md5(raw).hexdigest() != DATA_MD5:
        raise ValueError("Official archive MD5 mismatch")
    csv_bytes = _download(directory / "source_mapping.csv", MAPPING_URL, MAPPING_SHA256, 2 * 1024 * 1024)
    rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    mapping = {(row["split"], int(row["index"])): row["image_id"] for row in rows}
    with np.load(io.BytesIO(raw), allow_pickle=False) as data:
        arrays = {key: data[key] for key in data.files}
    if len(mapping) != sum(SPLITS.values()) or any(len(arrays[s + "_images"]) != n for s, n in SPLITS.items()):
        raise ValueError("Official source mapping or split counts changed")
    selected, audit = clean_split_indices(arrays, mapping)
    return arrays, selected, audit


def select_balanced_threshold(labels, probabilities):
    """Choose a threshold on validation balanced accuracy, without test scores."""
    labels, probabilities = np.asarray(labels), np.asarray(probabilities)
    if labels.ndim != 1 or labels.shape != probabilities.shape or set(labels.tolist()) != {0, 1}:
        raise ValueError("Threshold selection requires both classes and matching scores")
    if not np.isfinite(probabilities).all() or np.any((probabilities < 0) | (probabilities > 1)):
        raise ValueError("Threshold selection requires finite probabilities")
    order = np.argsort(probabilities, kind="stable")
    sorted_scores, sorted_labels = probabilities[order], labels[order]
    candidates = np.unique(np.r_[0.5, sorted_scores])
    positions = np.searchsorted(sorted_scores, candidates, side="left")
    positives = np.r_[0, np.cumsum(sorted_labels)]
    true_positive = positives[-1] - positives[positions]
    true_negative = positions - positives[positions]
    score = (true_positive / positives[-1] + true_negative / (len(labels) - positives[-1])) / 2
    chosen = np.lexsort((candidates, -np.abs(candidates - 0.5), score))[-1]
    return float(candidates[chosen])


def train(directory, output, epochs=12, batch_size=64, seed=42, architecture=SPATIAL_ARCHITECTURE,
          threshold_policy="validation_balanced_accuracy"):
    if Path(output).exists():
        raise ValueError("Choose a new output directory; model versions are never overwritten")
    if architecture not in {ARCHITECTURE, SPATIAL_ARCHITECTURE} or threshold_policy not in {"validation_f1", "validation_balanced_accuracy"}:
        raise ValueError("Unsupported architecture or threshold policy")
    if not 1 <= epochs <= 40 or not 1 <= batch_size <= 128:
        raise ValueError("Expected 1..40 epochs and batch size 1..128")
    arrays, selected, audit = load_public_data(directory)
    import torch
    from torch.utils.data import DataLoader, Dataset

    class Images(Dataset):
        def __init__(self, split):
            self.split = split
        def __len__(self):
            return len(selected[self.split])
        def __getitem__(self, position):
            index = selected[self.split][position]
            stream = io.BytesIO()
            Image.fromarray(arrays[self.split + "_images"][index]).save(stream, "PNG")
            values = preprocess_image_bytes(stream.getvalue(), PUBLIC_PNEUMONIA_PREPROCESSING)
            label = float(arrays[self.split + "_labels"][index, 0])
            return torch.from_numpy(values), torch.tensor([label], dtype=torch.float32)

    previous_threads = torch.get_num_threads()
    torch.set_num_threads(min(2, previous_threads))
    started, history = perf_counter(), []
    try:
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            model = build_image_model(architecture)
            generator = torch.Generator().manual_seed(seed)
            loaders = {split: DataLoader(Images(split), batch_size=batch_size, shuffle=(split == "train"),
                                          generator=generator, num_workers=0) for split in SPLITS}
            train_labels = arrays["train_labels"].reshape(-1)[selected["train"]]
            # Optimize unweighted log loss to avoid baking class weights into
            # the probability scale; thresholding is selected on validation.
            loss_function = torch.nn.BCEWithLogitsLoss()
            optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
            scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=2, factor=0.5)

            def score(split):
                model.eval()
                scores = []
                with torch.inference_mode():
                    for images, _ in loaders[split]:
                        probabilities = torch.sigmoid(model(images)).reshape(-1)
                        if not torch.isfinite(probabilities).all():
                            raise ValueError("Nonfinite model score")
                        scores.extend(probabilities.tolist())
                return np.asarray(scores)

            best_loss, best_epoch, best_state = float("inf"), None, None
            validation_labels = arrays["val_labels"].reshape(-1)[selected["val"]]
            for epoch in range(epochs):
                model.train()
                cumulative = 0.0
                for images, labels in loaders["train"]:
                    optimizer.zero_grad(set_to_none=True)
                    loss = loss_function(model(images), labels)
                    if not torch.isfinite(loss):
                        raise ValueError("Nonfinite training loss")
                    loss.backward()
                    optimizer.step()
                    cumulative += float(loss.detach()) * len(images)
                validation_scores = score("val")
                metrics = binary_classification_metrics(validation_labels, validation_scores)
                scheduler.step(metrics["log_loss"])
                history.append({"epoch": epoch + 1, "train_log_loss": cumulative / len(train_labels), "validation_log_loss": metrics["log_loss"], "validation_auroc": metrics["auroc"]})
                print(json.dumps(history[-1]), flush=True)
                if metrics["log_loss"] < best_loss:
                    best_loss, best_epoch = metrics["log_loss"], epoch + 1
                    best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
            model.load_state_dict(best_state)
            validation_scores = score("val")
            threshold = (select_balanced_threshold(validation_labels, validation_scores) if threshold_policy == "validation_balanced_accuracy"
                         else select_validation_threshold(validation_labels, validation_scores))
            validation_evaluation = binary_classification_metrics(validation_labels, validation_scores, threshold)
            test_scores = score("test")  # Parameters and threshold are now locked.
    finally:
        torch.set_num_threads(previous_threads)
    test_labels = arrays["test_labels"].reshape(-1)[selected["test"]]
    evaluation = binary_classification_metrics(test_labels, test_scores, threshold)
    evaluation["confidence_intervals"] = None
    split_counts = {"validation" if split == "val" else split: {key: counts[key] for key in ("images", "source_cases", "positive", "negative")}
                    for split, counts in audit["splits"].items()}
    metadata = {"data_source": "public_benchmark_deduplicated_splits", "dataset": "PneumoniaMNIST",
                "dataset_sha256": DATA_SHA256, "source_mapping_sha256": MAPPING_SHA256,
                "annotation_manifest_sha256": hashlib.sha256(json.dumps(audit, sort_keys=True).encode()).hexdigest(),
                "dataset_url": DATA_URL, "license": "CC BY 4.0", "reference": "https://doi.org/10.1038/s41597-022-01721-8",
                "patient_identity_verified": False, "training_excludes_holdout_source_cases": True,
                "clinical_use_validated": False, "scope": "Pediatric low-resolution public research benchmark only",
                "split_counts": split_counts, "selected_epoch": best_epoch, "epochs_requested": epochs,
                "checkpoint_selection": "minimum_validation_log_loss", "threshold_policy": threshold_policy,
                "loss_function": "unweighted_binary_cross_entropy_with_logits", "architecture": architecture,
                "seed": seed, "batch_size": batch_size, "learning_rate": 0.001, "history": history, "split_audit": audit}
    manifest = write_image_bundle(output, best_state, disease="pneumonia", threshold=threshold,
                                  training_metadata=metadata, preprocessing=PUBLIC_PNEUMONIA_PREPROCESSING, architecture=architecture)
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "model_id": manifest["model_id"],
              "clinical_use_validated": False, "data_source": metadata["data_source"], "dataset": metadata["dataset"],
              "evaluation": evaluation, "validation_evaluation": validation_evaluation,
              "selection": {"epoch": best_epoch, "threshold": threshold, "architecture": architecture},
              "split_audit": audit, "training_seconds": round(perf_counter() - started, 2),
              "limitations": ["28px pediatric benchmark; no clinical, adult or hospital-external evaluation.",
                              "Source case tokens are unverified grouping proxies, not authenticated patient identities.",
                              "Training removes holdout source cases and duplicates, so counts differ from the official benchmark.",
                              "No confidence intervals are claimed because patient identity and independence are unverified.",
                              "One seed; scores are uncalibrated. Dataset labels are not new clinician adjudications."],
              "test_predictions": [{"official_test_index": int(index), "reference_label": int(label), "probability": float(probability)}
                                   for index, label, probability in zip(selected["test"], test_labels, test_scores)]}
    report["evaluation_role"] = "development_benchmark; a previous baseline already exposed this test split"
    report["limitations"].append("The test split has been used for development comparisons; a new external cohort is required for confirmatory evaluation.")
    Path(output, "evaluation.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    Path(output, "ATTRIBUTION.md").write_text("PneumoniaMNIST / MedMNIST v2, Yang et al., Scientific Data 2023, https://doi.org/10.1038/s41597-022-01721-8. Dataset CC BY 4.0. Source pediatric chest X-ray study: Kermany et al., Cell 2018, https://doi.org/10.1016/j.cell.2018.02.010. This derivative removes holdout source cases and duplicates. Research only; not clinical use.\n", encoding="utf-8")
    reloaded = ResearchImageModel.load(output)
    first = io.BytesIO()
    Image.fromarray(arrays["test_images"][selected["test"][0]]).save(first, "PNG")
    if abs(reloaded.predict(first.getvalue()) - test_scores[0]) > 1e-5:
        raise ValueError("Exported model does not reproduce the evaluated preprocessing and score")
    print(json.dumps({"model_directory": str(Path(output).resolve()), "accuracy": evaluation["accuracy"], "precision": evaluation["precision"], "recall": evaluation["recall"], "auroc": evaluation["auroc"]}), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/public_benchmarks/pneumoniamnist"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--architecture", choices=[ARCHITECTURE, SPATIAL_ARCHITECTURE], default=SPATIAL_ARCHITECTURE)
    parser.add_argument("--threshold-policy", choices=["validation_f1", "validation_balanced_accuracy"], default="validation_balanced_accuracy")
    args = parser.parse_args()
    train(args.data_dir, args.output, args.epochs, args.batch_size, args.seed, args.architecture, args.threshold_policy)


if __name__ == "__main__":
    main()
