"""Lightweight CPU inference engine for the 7-class DermaMNIST research baseline."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import torch
import torch.nn as nn
from torchvision import models, transforms

DERMA_CLASSES = ["akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"]
DERMA_LABELS = {
    "akiec": "Actinic keratoses and intraepithelial carcinoma (akiec)",
    "bcc": "Basal cell carcinoma (bcc)",
    "bkl": "Benign keratosis-like lesions (bkl)",
    "df": "Dermatofibroma (df)",
    "mel": "Melanoma (mel)",
    "nv": "Melanocytic nevi (nv)",
    "vasc": "Vascular lesions (vasc)",
}


class _DermaSpatialCNN(nn.Module):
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


class DermaResearchEngine:
    def __init__(self, bundle_dir: Path | None = None) -> None:
        artifacts = Path(__file__).resolve().parents[1] / "artifacts"
        effb0_dir = artifacts / "derma-224-effb0"
        self.bundle_dir = bundle_dir or (effb0_dir if (effb0_dir / "weights.pt").exists() else artifacts / "dermamnist-v1")
        self.manifest: dict[str, Any] | None = None
        self.model: nn.Module | None = None
        self.image_size: int = 28
        self.use_imagenet_norm: bool = False
        self.load_error: str | None = None
        self._load()

    def _load(self) -> None:
        manifest_path = self.bundle_dir / "manifest.json"
        weights_path = self.bundle_dir / "weights.pt"
        if not manifest_path.exists() or not weights_path.exists():
            self.load_error = "DermaMNIST model bundle not found."
            return
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("architecture") == "efficientnet_b0":
                class_names = manifest.get("class_names") or DERMA_CLASSES
                manifest.setdefault("class_names", class_names)
                manifest.setdefault("class_labels", [DERMA_LABELS[c] for c in class_names])
                model = models.efficientnet_b0(weights=None)
                model.classifier[1] = nn.Linear(model.classifier[1].in_features, len(class_names))
                self.image_size = int(manifest.get("image_size", 224))
                self.use_imagenet_norm = True
            else:
                model = _DermaSpatialCNN(num_classes=len(manifest["class_names"]))
                self.image_size = 28
                self.use_imagenet_norm = False
            state = torch.load(weights_path, map_location="cpu", weights_only=True)
            model.load_state_dict(state)
            model.eval()
            self.manifest = manifest
            self.model = model
            self.load_error = None
        except Exception as exc:
            self.load_error = f"Failed to load DermaMNIST bundle: {exc}"

    @property
    def available(self) -> bool:
        return self.model is not None and self.manifest is not None

    def status(self) -> dict[str, Any]:
        if not self.available or not self.manifest:
            return {"available": False, "disease": "skin_lesion", "reason": self.load_error}
        return {
            "available": True,
            "disease": "skin_lesion",
            "modality": "dermatoscopy",
            "model_id": self.manifest["model_id"],
            "classes": self.manifest["class_names"],
            "class_labels": self.manifest["class_labels"],
            "research_only": True,
            "clinical_use": False,
        }

    @torch.no_grad()
    def predict_bytes(self, raw_bytes: bytes) -> dict[str, Any]:
        if not self.available or self.model is None or self.manifest is None:
            raise RuntimeError(self.load_error or "DermaMNIST model unavailable.")
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        if self.use_imagenet_norm:
            tf = transforms.Compose([
                transforms.Resize((self.image_size, self.image_size)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ])
            tensor = tf(img).unsqueeze(0)
            note = f"Research-only 7-class DermaMNIST EfficientNet-B0 ({self.image_size}x{self.image_size}). Not a clinical diagnosis."
        else:
            img = img.resize((28, 28), Image.Resampling.BILINEAR)
            arr = np.asarray(img, dtype=np.float32) / 255.0
            tensor = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0)
            note = "Research-only 7-class DermaMNIST baseline (28x28). Not a clinical diagnosis."
        probs = torch.softmax(self.model(tensor), dim=1)[0].numpy()
        best_idx = int(np.argmax(probs))
        class_names = self.manifest["class_names"]
        class_labels = self.manifest["class_labels"]
        return {
            "disease": "skin_lesion",
            "modality": "dermatoscopy",
            "model_id": self.manifest["model_id"],
            "predicted_class": class_names[best_idx],
            "predicted_label": class_labels[best_idx],
            "confidence": round(float(probs[best_idx]), 4),
            "probabilities": {
                class_names[i]: round(float(probs[i]), 4)
                for i in range(len(class_names))
            },
            "research_only": True,
            "clinical_use": False,
            "note": note,
        }
