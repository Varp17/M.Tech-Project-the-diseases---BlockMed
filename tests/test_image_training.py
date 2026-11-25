"""Generated-image software fixtures, never clinical training evidence."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest

from experiments.train_image_baseline import (prepare_training_records, select_validation_threshold,
                                             train_from_manifest)
from src.evaluation import binary_classification_metrics
from src.image_model import ResearchImageModel, manifest_model_id, preprocess_image_bytes


def fixture_inputs(directory):
    directory.mkdir(parents=True, exist_ok=True)
    rows, mapping = [], {}
    for index, (split, label) in enumerate((split, label) for split in ("train", "validation", "test") for label in (0, 1)):
        image = Image.new("RGB", (40 + index, 30), (25 + label * 180, 50 + label * 130, 10 + index))
        path = directory / f"fixture-{index}.png"
        image.save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        identity = f"fixture-{index}"
        rows.append({"id": identity, "revision": 1, "sample_id": identity, "patient_id": identity,
                     "hospital_id": "synthetic-fixture-site", "source": "synthetic", "disease": "breast_cancer",
                     "split": split, "reference_label": label, "review_status": "reviewed",
                     "reference_standard": "simulation", "image_sha256": digest})
        mapping[identity] = {"path": str(path), "revision": 1, "image_sha256": digest}
    return {"fixture_only": True, "items": rows}, mapping


@pytest.fixture(scope="module")
def trained_fixture(tmp_path_factory):
    directory = tmp_path_factory.mktemp("image-training-software-fixture")
    manifest, mapping = fixture_inputs(directory / "images")
    output = directory / "fixture-model"
    result = train_from_manifest(manifest, mapping, "breast_cancer", output,
                                 epochs=1, batch_size=2, bootstrap_samples=20, fixture_only=True)
    return manifest, mapping, output, result


def test_fixture_train_export_and_safe_reload(trained_fixture):
    manifest, mapping, output, result = trained_fixture
    assert result["model_manifest"]["fixture_only"] is True
    assert result["model_manifest"]["clinical_use"] is False
    assert result["model_manifest"]["training"]["data_source"] == "synthetic_test_fixture"
    assert result["evaluation"]["data_source"] == "synthetic_test_fixture"
    assert all(result["model_manifest"]["training"]["split_counts"][split]["images"] == 2
               for split in ("train", "validation", "test"))
    with pytest.raises(ValueError, match="fixture models"):
        ResearchImageModel.load(output)
    model = ResearchImageModel.load(output, allow_fixture=True)
    record = manifest["items"][-1]
    content = Path(mapping[record["id"]]["path"]).read_bytes()
    probability = model.predict(content)
    saved = json.loads((output / "test_predictions.json").read_text())
    predicted = next(row for row in saved["items"] if row["annotation_id"] == record["id"])
    assert 0 <= probability <= 1
    assert probability == pytest.approx(predicted["probability"], abs=1e-6)
    assert predicted["image_sha256"] == record["image_sha256"]
    assert predicted["revision"] == record["revision"]
    assert model.disease == "breast_cancer" and model.model_id == result["model_manifest"]["model_id"]
    with pytest.raises(ValueError, match="already exists"):
        train_from_manifest(manifest, mapping, "breast_cancer", output, fixture_only=True)


def test_shared_preprocessing_preserves_aspect_and_has_no_fitted_statistics():
    content = io.BytesIO()
    Image.new("RGB", (80, 40), (255, 0, 0)).save(content, "PNG")
    tensor = preprocess_image_bytes(content.getvalue())
    assert tensor.shape == (3, 128, 128)
    assert tensor.dtype == np.float32
    np.testing.assert_array_equal(tensor[:, 64, 64], [1, 0, 0])
    np.testing.assert_allclose(tensor[:, 0, 0], [127/255] * 3)
    assert tensor.flags.c_contiguous


def test_grad_cam_is_model_derived_and_leaves_no_hooks_or_parameter_gradients(trained_fixture):
    _, mapping, output, _ = trained_fixture
    model = ResearchImageModel.load(output, allow_fixture=True)
    content = Path(next(iter(mapping.values()))["path"]).read_bytes()
    import torch
    # A fixed signed head lets this fixture exercise both meaningful activation
    # and constant-map abstention; it is never a clinical model artifact.
    with torch.no_grad():
        model._model[8].weight.fill_(.1)
    first = model.explain(content, positive=True)
    assert first["method"] == "Grad-CAM"
    if first["available"]:
        assert first["overlay_b64"].startswith("data:image/png;base64,")
        assert first["target_reference_label"] == 1
    assert len(model._model[4]._forward_hooks) == 0
    assert all(parameter.grad is None for parameter in model._model.parameters())
    with torch.no_grad():
        model._model[8].weight.zero_()
    empty = model.explain(content, positive=True)
    assert empty["available"] is False


def test_fixture_data_cannot_be_silently_used_as_reviewed_real_images(tmp_path):
    manifest, mapping = fixture_inputs(tmp_path / "images")
    with pytest.raises(ValueError, match="Fixture manifests"):
        prepare_training_records(manifest, mapping, "breast_cancer")
    del manifest["fixture_only"]
    with pytest.raises(ValueError, match="No reviewed real-image"):
        prepare_training_records(manifest, mapping, "breast_cancer")


def test_training_refuses_split_leakage_stale_revision_bad_sha_and_missing_classes(tmp_path):
    manifest, mapping = fixture_inputs(tmp_path / "images")
    leaked = deepcopy(manifest)
    leaked["items"][2]["patient_id"] = " fixture-0 "
    with pytest.raises(ValueError, match="split leakage"):
        prepare_training_records(leaked, mapping, "breast_cancer", fixture_only=True)
    stale = deepcopy(mapping)
    stale["fixture-0"]["revision"] = 2
    with pytest.raises(ValueError, match="revision"):
        prepare_training_records(manifest, stale, "breast_cancer", fixture_only=True)
    invalid = deepcopy(manifest)
    invalid["items"][0]["image_sha256"] = "f" * 64
    bad_map = deepcopy(mapping)
    bad_map["fixture-0"]["image_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="file SHA-256"):
        prepare_training_records(invalid, bad_map, "breast_cancer", fixture_only=True)
    no_positive = deepcopy(manifest)
    no_positive["items"][1]["reference_label"] = 0
    with pytest.raises(ValueError, match="both binary classes"):
        prepare_training_records(no_positive, mapping, "breast_cancer", fixture_only=True)


def test_model_loader_refuses_tampered_weights_manifest_and_escaped_paths(trained_fixture, tmp_path):
    _, _, output, _ = trained_fixture
    tampered = tmp_path / "tampered-weights"
    shutil.copytree(output, tampered)
    with (tampered / "weights.pt").open("ab") as stream:
        stream.write(b"unexpected")
    with pytest.raises(ValueError, match="SHA-256"):
        ResearchImageModel.load(tampered, allow_fixture=True)
    changed = tmp_path / "changed-manifest"
    shutil.copytree(output, changed)
    manifest = json.loads((changed / "manifest.json").read_text())
    manifest["threshold"] = .9
    (changed / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="identity mismatch"):
        ResearchImageModel.load(changed, allow_fixture=True)
    manifest["weights_file"] = "../weights.pt"
    manifest["model_id"] = manifest_model_id(manifest)
    (changed / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="in-bundle"):
        ResearchImageModel.load(changed, allow_fixture=True)


def test_application_loader_requires_real_reviewed_training_provenance(trained_fixture, tmp_path):
    _, _, output, _ = trained_fixture
    changed = tmp_path / "missing-provenance"
    shutil.copytree(output, changed)
    manifest = json.loads((changed / "manifest.json").read_text())
    # Merely flipping a fixture flag cannot activate a software-test model.
    manifest["fixture_only"] = False
    manifest["model_id"] = manifest_model_id(manifest)
    (changed / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="training provenance"):
        ResearchImageModel.load(changed)
    manifest["training"] = {}
    manifest["model_id"] = manifest_model_id(manifest)
    (changed / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="training provenance"):
        ResearchImageModel.load(changed)


def test_validation_threshold_search_matches_exhaustive_tied_score_reference():
    labels = np.array([0, 1, 1, 0, 1])
    scores = np.array([.1, .3, .3, .7, .9])
    candidates = np.unique(np.r_[.5, scores])
    expected = max(candidates, key=lambda candidate: (
        binary_classification_metrics(labels, scores, candidate)["f1_score"], -abs(candidate - .5), candidate))
    assert select_validation_threshold(labels, scores) == expected
