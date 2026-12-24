"""Train a 7-class skin lesion research baseline on DermaMNIST (Zenodo official npz).

Research-only prototype benchmark (28x28 RGB dermatoscopic images).
Not clinically validated.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from time import perf_counter
import urllib.request

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

DATA_URL = "https://zenodo.org/records/10519652/files/dermamnist.npz?download=1"
CLASS_NAMES = [
    "akiec",  # Actinic keratoses and intraepithelial carcinoma
    "bcc",    # Basal cell carcinoma
    "bkl",    # Benign keratosis-like lesions
    "df",     # Dermatofibroma
    "mel",    # Melanoma
    "nv",     # Melanocytic nevi
    "vasc",   # Vascular lesions
]
CLASS_LABELS = [
    "Actinic keratoses (akiec)",
    "Basal cell carcinoma (bcc)",
    "Benign keratosis-like lesions (bkl)",
    "Dermatofibroma (df)",
    "Melanoma (mel)",
    "Melanocytic nevi (nv)",
    "Vascular lesions (vasc)",
]


class DermaSpatialCNN(nn.Module):
    def __init__(self, num_classes: int = 7) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(64, 128, kernel_size=3, padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.AdaptiveAvgPool2d(1),
        )
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(0.25),
            nn.Linear(128, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.features(x))


def _download_npz(path: Path) -> tuple[bytes, str]:
    if path.exists():
        data = path.read_bytes()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(DATA_URL, timeout=120) as resp:
            data = resp.read()
        path.write_bytes(data)
    return data, hashlib.sha256(data).hexdigest()


def _deduplicate(arrays: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict]:
    hashes: dict[str, list[str]] = {}
    for split in ("train", "val", "test"):
        imgs = arrays[f"{split}_images"]
        hashes[split] = [hashlib.sha256(img.tobytes()).hexdigest() for img in imgs]

    heldout = set(hashes["val"]) | set(hashes["test"])
    selected: dict[str, np.ndarray] = {}
    audit: dict = {
        "patient_identity_verified": False,
        "original_exact_image_overlap": {
            "train_val": len(set(hashes["train"]) & set(hashes["val"])),
            "train_test": len(set(hashes["train"]) & set(hashes["test"])),
            "val_test": len(set(hashes["val"]) & set(hashes["test"])),
        },
        "splits": {},
    }
    for split in ("train", "val", "test"):
        seen: set[str] = set()
        keep: list[int] = []
        removed_holdout = 0
        removed_dup = 0
        for idx, h in enumerate(hashes[split]):
            if split == "train" and h in heldout:
                removed_holdout += 1
                continue
            if h in seen:
                removed_dup += 1
                continue
            seen.add(h)
            keep.append(idx)
        keep_arr = np.array(keep, dtype=np.int64)
        selected[f"{split}_images"] = arrays[f"{split}_images"][keep_arr]
        selected[f"{split}_labels"] = arrays[f"{split}_labels"].reshape(-1)[keep_arr].astype(np.int64)
        audit["splits"][split] = {
            "original_images": int(len(arrays[f"{split}_images"])),
            "images": int(len(keep)),
            "removed_holdout_overlap": removed_holdout,
            "removed_exact_duplicates": removed_dup,
            "class_counts": {
                CLASS_NAMES[c]: int(np.sum(selected[f"{split}_labels"] == c))
                for c in range(len(CLASS_NAMES))
            },
        }
    return selected, audit


def _to_tensor(images: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(images.transpose(0, 3, 1, 2).astype(np.float32) / 255.0)


@torch.no_grad()
def _evaluate(model: nn.Module, loader: DataLoader, device: torch.device) -> dict:
    model.eval()
    y_true: list[int] = []
    y_pred: list[int] = []
    for xb, yb in loader:
        logits = model(xb.to(device))
        preds = logits.argmax(dim=1).cpu().numpy()
        y_pred.extend(preds.tolist())
        y_true.extend(yb.numpy().tolist())
    acc = float(accuracy_score(y_true, y_pred))
    p_m, r_m, f_m, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    p_c, r_c, f_c, s_c = precision_recall_fscore_support(
        y_true, y_pred, labels=list(range(len(CLASS_NAMES))), zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(CLASS_NAMES)))).tolist()
    return {
        "sample_count": len(y_true),
        "accuracy": round(acc, 4),
        "macro_precision": round(float(p_m), 4),
        "macro_recall": round(float(r_m), 4),
        "macro_f1": round(float(f_m), 4),
        "per_class": {
            CLASS_NAMES[i]: {
                "label": CLASS_LABELS[i],
                "precision": round(float(p_c[i]), 4),
                "recall": round(float(r_c[i]), 4),
                "f1_score": round(float(f_c[i]), 4),
                "support": int(s_c[i]),
            }
            for i in range(len(CLASS_NAMES))
        },
        "confusion_matrix": cm,
        "class_names": CLASS_NAMES,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Train DermaMNIST 7-class research model.")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cache", type=Path, default=Path("data/public/dermamnist.npz"))
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/dermamnist-v1"))
    args = parser.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = torch.device("cpu")

    print(f"Downloading/loading {args.cache}...")
    _, npz_sha256 = _download_npz(args.cache)
    raw = np.load(args.cache)
    arrays = {k: raw[k] for k in raw.files}

    data, split_audit = _deduplicate(arrays)
    split_audit["dataset"] = "DermaMNIST"
    split_audit["source_url"] = DATA_URL
    split_audit["npz_sha256"] = npz_sha256

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "split_audit.json").write_text(json.dumps(split_audit, indent=2) + "\n", encoding="utf-8")

    train_ds = TensorDataset(_to_tensor(data["train_images"]), torch.from_numpy(data["train_labels"]))
    val_ds = TensorDataset(_to_tensor(data["val_images"]), torch.from_numpy(data["val_labels"]))
    test_ds = TensorDataset(_to_tensor(data["test_images"]), torch.from_numpy(data["test_labels"]))

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)
    test_loader = DataLoader(test_ds, batch_size=args.batch_size, shuffle=False)

    model = DermaSpatialCNN(num_classes=len(CLASS_NAMES)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    criterion = nn.CrossEntropyLoss()

    best_val_acc = -1.0
    best_epoch = 0
    best_state = None
    history: list[dict] = []

    t0 = perf_counter()
    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        for xb, yb in train_loader:
            optimizer.zero_grad()
            loss = criterion(model(xb.to(device)), yb.to(device))
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(yb)
        avg_loss = total_loss / len(train_ds)
        val_metrics = _evaluate(model, val_loader, device)
        history.append({"epoch": epoch, "train_loss": round(avg_loss, 4), "val_accuracy": val_metrics["accuracy"], "val_macro_f1": val_metrics["macro_f1"]})
        print(f"Epoch {epoch:02d}/{args.epochs} | loss={avg_loss:.4f} | val_acc={val_metrics['accuracy']:.4f} | val_f1={val_metrics['macro_f1']:.4f}")
        if val_metrics["accuracy"] > best_val_acc:
            best_val_acc = val_metrics["accuracy"]
            best_epoch = epoch
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
    train_seconds = round(perf_counter() - t0, 2)

    assert best_state is not None
    model.load_state_dict(best_state)
    val_final = _evaluate(model, val_loader, device)
    test_final = _evaluate(model, test_loader, device)

    weights_path = args.out_dir / "weights.pt"
    torch.save(best_state, weights_path)
    weights_sha256 = hashlib.sha256(weights_path.read_bytes()).hexdigest()

    manifest = {
        "model_id": f"derma-public-v1-{weights_sha256[:16]}",
        "disease": "skin_lesion",
        "modality": "dermatoscopy",
        "architecture": "derma_spatial_cnn_v1",
        "dataset": "DermaMNIST",
        "class_names": CLASS_NAMES,
        "class_labels": CLASS_LABELS,
        "input_size": [28, 28, 3],
        "weights_sha256": weights_sha256,
        "clinical_use_validated": False,
        "purpose": "research_only",
        "best_epoch": best_epoch,
        "training_seconds": train_seconds,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    evaluation = {
        "model_id": manifest["model_id"],
        "dataset": "DermaMNIST",
        "clinical_use_validated": False,
        "best_epoch": best_epoch,
        "training_seconds": train_seconds,
        "history": history,
        "validation": val_final,
        "test": test_final,
        "split_audit": split_audit,
        "generated_at": manifest["generated_at"],
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (args.out_dir / "evaluation.json").write_text(json.dumps(evaluation, indent=2) + "\n", encoding="utf-8")
    print(f"DONE | Test Acc={test_final['accuracy']:.4f} | Macro F1={test_final['macro_f1']:.4f} | Saved to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
