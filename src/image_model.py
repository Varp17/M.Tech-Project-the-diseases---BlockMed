"""Optional CPU image baseline, with no network downloads or clinical claims.

PyTorch is imported only when building/loading a model or making a prediction.
The default application does not load a model. Bundles contain tensors only,
fixed preprocessing, a single disease, and verifiable content identities.
"""
import hashlib
import base64
import io
import json
from copy import deepcopy
from pathlib import Path
import re
import warnings

import numpy as np
from PIL import Image, ImageOps


ARCHITECTURE = "blockmed_tiny_cnn_v1"
SPATIAL_ARCHITECTURE = "blockmed_spatial_cnn_v2"
DISEASES = {"breast_cancer", "tuberculosis", "pneumonia", "melanoma"}
PREPROCESSING = {
    "schema": "rgb_letterbox_v1", "size": [128, 128],
    "resampling": "bilinear", "padding_rgb": [127, 127, 127],
    "normalization": "divide_by_255", "exif_orientation": True,
}
PUBLIC_PNEUMONIA_PREPROCESSING = {
    **PREPROCESSING, "schema": "pneumoniamnist28_center_crop_then_rgb_letterbox_v1",
    "source_size": [28, 28], "grayscale": True,
}
MAX_IMAGE_PIXELS = 16_000_000
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def preprocess_image_bytes(content: bytes, preprocessing=None) -> np.ndarray:
    """Fixed RGB CHW float32 preprocessing shared by training and inference."""
    preprocessing = PREPROCESSING if preprocessing is None else preprocessing
    if preprocessing not in (PREPROCESSING, PUBLIC_PNEUMONIA_PREPROCESSING):
        raise ValueError("Unsupported image preprocessing schema")
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Expected a nonempty image of at most 20 MiB")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(content)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP", "BMP", "TIFF"}:
                raise ValueError("Unsupported image format")
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds the 16 megapixel processing limit")
            image = ImageOps.exif_transpose(source)
            if preprocessing == PUBLIC_PNEUMONIA_PREPROCESSING:
                # Reproduce the benchmark input scope; upscaling does not
                # recreate diagnostic detail removed by the 28px source.
                side = min(image.size)
                left, top = (image.width - side) // 2, (image.height - side) // 2
                image = image.crop((left, top, left + side, top + side)).convert("L")
                image = image.resize((28, 28), Image.Resampling.BILINEAR)
            image = image.convert("RGB")
            image = ImageOps.contain(image, tuple(PREPROCESSING["size"]), Image.Resampling.BILINEAR)
            canvas = Image.new("RGB", tuple(PREPROCESSING["size"]), tuple(PREPROCESSING["padding_rgb"]))
            canvas.paste(image, ((canvas.width - image.width) // 2, (canvas.height - image.height) // 2))
    return np.ascontiguousarray(np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1) / 255.0)


def build_image_model(architecture=ARCHITECTURE):
    """Small supervised baseline. Random initialization; no pretrained weights."""
    import torch.nn as nn
    if architecture == SPATIAL_ARCHITECTURE:
        return nn.Sequential(
            nn.Conv2d(3, 16, 5, stride=2, padding=2), nn.ReLU(),
            nn.Conv2d(16, 32, 3, stride=2, padding=1), nn.ReLU(),
            nn.Conv2d(32, 64, 3, stride=2, padding=1), nn.ReLU(),
            nn.AdaptiveAvgPool2d((4, 4)), nn.Flatten(),
            nn.Linear(64 * 4 * 4, 64), nn.ReLU(), nn.Linear(64, 1),
        )
    if architecture != ARCHITECTURE:
        raise ValueError("Unsupported image architecture")
    return nn.Sequential(
        nn.Conv2d(3, 16, 3, stride=2, padding=1), nn.ReLU(),
        nn.Conv2d(16, 32, 3, stride=2, padding=1), nn.ReLU(),
        nn.Conv2d(32, 64, 3, stride=2, padding=1), nn.ReLU(),
        nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(64, 1),
    )


def manifest_model_id(manifest):
    content = {key: value for key, value in manifest.items() if key != "model_id"}
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return f"blockmed-image-v1-{digest}"


def write_image_bundle(directory, state_dict, *, disease, threshold, training_metadata,
                       fixture_only=False, preprocessing=None, architecture=ARCHITECTURE):
    """Write a new bundle; existing directories are never overwritten."""
    import torch
    if architecture not in {ARCHITECTURE, SPATIAL_ARCHITECTURE} or disease not in DISEASES or not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("Invalid disease or decision threshold")
    preprocessing = PREPROCESSING if preprocessing is None else preprocessing
    if preprocessing not in (PREPROCESSING, PUBLIC_PNEUMONIA_PREPROCESSING):
        raise ValueError("Unsupported image preprocessing schema")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    # No module objects, optimizer, executable code or arbitrary pickle objects.
    weights = {key: tensor.detach().cpu().clone() for key, tensor in state_dict.items()}
    buffer = io.BytesIO()
    torch.save(weights, buffer)
    weight_bytes = buffer.getvalue()
    manifest = {
        "format_version": 1, "architecture": architecture, "disease": disease,
        "preprocessing": deepcopy(preprocessing), "threshold": float(threshold),
        "weights_file": "weights.pt", "weights_sha256": hashlib.sha256(weight_bytes).hexdigest(),
        "clinical_use": False, "calibrated": False, "purpose": "research_only",
        "fixture_only": bool(fixture_only), "positive_class": "reference_label_1",
        "training": training_metadata,
    }
    manifest["model_id"] = manifest_model_id(manifest)
    (directory / "weights.pt").write_bytes(weight_bytes)
    # Manifest last: a partially written bundle cannot appear loadable.
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest


class ResearchImageModel:
    def __init__(self, model, manifest, *, bundle_dir=None):
        self._model = model
        self.manifest = manifest
        self.disease = manifest["disease"]
        self.model_id = manifest["model_id"]
        self.threshold = manifest["threshold"]
        self.bundle_dir = Path(bundle_dir).resolve() if bundle_dir is not None else None

    @classmethod
    def load(cls, bundle_dir, *, allow_fixture=False):
        directory = Path(bundle_dir).resolve()
        manifest_path = (directory / "manifest.json").resolve()
        if manifest_path.parent != directory or manifest_path.stat().st_size > 1024 * 1024:
            raise ValueError("Invalid model manifest path or size")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (manifest.get("format_version") != 1 or manifest.get("architecture") not in {ARCHITECTURE, SPATIAL_ARCHITECTURE}
                or manifest.get("disease") not in DISEASES or manifest.get("preprocessing") not in (PREPROCESSING, PUBLIC_PNEUMONIA_PREPROCESSING)
                or manifest.get("purpose") != "research_only" or manifest.get("clinical_use") is not False
                or manifest.get("calibrated") is not False or manifest.get("positive_class") != "reference_label_1"):
            raise ValueError("Unsupported model schema, preprocessing or intended use")
        if not isinstance(manifest.get("fixture_only"), bool):
            raise ValueError("Model fixture status must be explicit")
        if manifest["fixture_only"] and not allow_fixture:
            raise ValueError("Synthetic fixture models cannot be activated in the application")
        training = manifest.get("training")
        expected_source = "synthetic_test_fixture" if manifest["fixture_only"] else "reviewed_real_image_annotations"
        public_benchmark = (not manifest["fixture_only"] and isinstance(training, dict)
                            and training.get("data_source") == "public_benchmark_deduplicated_splits")
        if (not isinstance(training, dict) or (not public_benchmark and training.get("data_source") != expected_source)
                or not isinstance(training.get("annotation_manifest_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", training["annotation_manifest_sha256"])
                or training.get("checkpoint_selection") != "minimum_validation_log_loss"
                or training.get("threshold_policy") not in {"fixed", "validation_f1", "validation_balanced_accuracy"}):
            raise ValueError("Missing or invalid reviewed-image training provenance")
        selected, requested = training.get("selected_epoch"), training.get("epochs_requested")
        if (isinstance(selected, bool) or not isinstance(selected, int)
                or isinstance(requested, bool) or not isinstance(requested, int)
                or not 1 <= selected <= requested <= 200):
            raise ValueError("Invalid training epoch provenance")
        split_counts = training.get("split_counts")
        if not isinstance(split_counts, dict) or set(split_counts) != {"train", "validation", "test"}:
            raise ValueError("Missing official split provenance")
        governed_snapshot = (
            not public_benchmark
            and not manifest["fixture_only"]
            and isinstance(training.get("snapshot_id"), str)
            and bool(training["snapshot_id"].strip())
        )
        for split_name, counts in split_counts.items():
            required_counts = ("images", "source_cases", "positive", "negative") if public_benchmark else ("images", "patients", "positive", "negative")
            if (not isinstance(counts, dict) or any(isinstance(counts.get(key), bool)
                    or not isinstance(counts.get(key), int) for key in required_counts)
                    or counts["images"] != counts["positive"] + counts["negative"]):
                raise ValueError("Invalid class/patient split provenance")
            group_key = "source_cases" if public_benchmark else "patients"
            if governed_snapshot:
                if split_name == "train":
                    if counts["positive"] < 1 or counts["negative"] < 1 or not 2 <= counts[group_key] <= counts["images"]:
                        raise ValueError("Invalid class/patient split provenance")
                elif split_name == "validation":
                    if counts["images"] < 1 or not 1 <= counts[group_key] <= counts["images"]:
                        raise ValueError("Invalid class/patient split provenance")
                else:
                    if counts["images"] < 0 or not 0 <= counts[group_key] <= counts["images"]:
                        raise ValueError("Invalid class/patient split provenance")
            else:
                if (counts["positive"] < 1 or counts["negative"] < 1
                        or not 2 <= counts[group_key] <= counts["images"]):
                    raise ValueError("Invalid class/patient split provenance")
        if public_benchmark:
            if (manifest["disease"] != "pneumonia" or manifest["preprocessing"] != PUBLIC_PNEUMONIA_PREPROCESSING
                    or training.get("dataset") != "PneumoniaMNIST"
                    or training.get("dataset_sha256") != "e1792d3f03751cb101e99f19a63b3c1941436c988665f47853417b05be250cd8"
                    or training.get("source_mapping_sha256") != "e9c154017bcb8a84645d1e01eb077a6ebb2c6b1f44c16fe2bc43b9ef41c4a64b"
                    or training.get("patient_identity_verified") is not False
                    or training.get("training_excludes_holdout_source_cases") is not True
                    or training.get("clinical_use_validated") is not False):
                raise ValueError("Invalid public benchmark provenance or scope")
        elif manifest["preprocessing"] != PREPROCESSING:
            raise ValueError("Reviewed-image training requires its declared preprocessing")
        threshold = manifest.get("threshold")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not np.isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("Invalid model threshold")
        if manifest.get("model_id") != manifest_model_id(manifest):
            raise ValueError("Model manifest identity mismatch")
        if manifest.get("weights_file") != "weights.pt":
            raise ValueError("Only in-bundle weights.pt is supported")
        weight_path = (directory / manifest["weights_file"]).resolve()
        if weight_path.parent != directory or weight_path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Invalid model weights path or size")
        content = weight_path.read_bytes()
        if hashlib.sha256(content).hexdigest() != manifest.get("weights_sha256"):
            raise ValueError("Model weights SHA-256 mismatch")
        import torch
        # weights_only is mandatory: never fall back to arbitrary pickle loading.
        state = torch.load(io.BytesIO(content), map_location="cpu", weights_only=True)
        if not isinstance(state, dict) or not all(isinstance(key, str) and isinstance(value, torch.Tensor)
                                                 and torch.isfinite(value).all() for key, value in state.items()):
            raise ValueError("Expected finite tensor-only model parameters")
        with torch.random.fork_rng(devices=[]):
            model = build_image_model(manifest["architecture"])
        try:
            model.load_state_dict(state, strict=True)
        except RuntimeError as exc:
            raise ValueError("Model tensor schema mismatch") from exc
        model.eval()
        return cls(model, manifest, bundle_dir=directory)

    def predict(self, image_bytes: bytes) -> float:
        import torch
        tensor = torch.from_numpy(preprocess_image_bytes(image_bytes, self.manifest["preprocessing"])).unsqueeze(0)
        with torch.inference_mode():
            logit = self._model(tensor).reshape(-1)[0]
            if not torch.isfinite(logit):
                raise ValueError("Model produced a nonfinite score")
            return float(torch.sigmoid(logit).item())

    def explain(self, image_bytes: bytes, *, positive=None):
        """Target-gradient Grad-CAM on the processed image, never a lesion label.

        The map is computed from the actual final convolution activations and
        a signed binary logit. No attribution exists when the map is constant.
        Padding/cropping and low source resolution limit spatial interpretation.
        """
        import torch
        values = preprocess_image_bytes(image_bytes, self.manifest["preprocessing"])
        tensor = torch.from_numpy(values).unsqueeze(0).requires_grad_(True)
        activation = None

        def capture(module, inputs, output):
            nonlocal activation
            activation = output

        hook = self._model[4].register_forward_hook(capture)
        try:
            with torch.enable_grad():
                logit = self._model(tensor).reshape(-1)[0]
                if not torch.isfinite(logit):
                    raise ValueError("Nonfinite explanation target")
                if positive is None:
                    positive = bool(float(torch.sigmoid(logit).detach()) >= self.threshold)
                target = logit if positive else -logit
                gradients = torch.autograd.grad(target, activation, retain_graph=False, create_graph=False)[0]
                weights = gradients.mean(dim=(2, 3), keepdim=True)
                coarse = torch.relu((weights * activation).sum(dim=1))[0].detach().cpu().numpy()
        finally:
            hook.remove()
        maximum = float(coarse.max())
        if not np.isfinite(coarse).all() or maximum <= 1e-12 or float(coarse.max() - coarse.min()) <= 1e-12:
            return {"available": False, "method": "Grad-CAM", "reason": "The target produced no spatially discriminative activation map."}
        heatmap = Image.fromarray(np.uint8(np.clip(coarse / maximum, 0, 1) * 255)).resize((128, 128), Image.Resampling.BILINEAR)
        heat = np.asarray(heatmap, dtype=np.float32) / 255
        color = np.stack([heat, np.maximum(0, 1 - np.abs(2 * heat - 1)), 1 - heat], axis=2)
        original = values.transpose(1, 2, 0)
        overlay = Image.fromarray(np.uint8(np.clip(.65 * original + .35 * color, 0, 1) * 255))
        stream = io.BytesIO()
        overlay.save(stream, "PNG")
        return {"available": True, "method": "Grad-CAM", "target_reference_label": int(positive),
                "overlay_b64": "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode(),
                "model_id": self.model_id, "input_scope": "processed_128x128_model_input",
                "limitations": "Coarse model attribution, not a lesion annotation or proof of diagnosis. Model preprocessing may crop or resize the original image."}
