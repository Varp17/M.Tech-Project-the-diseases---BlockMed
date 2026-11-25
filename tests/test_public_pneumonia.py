import io

import numpy as np
from PIL import Image
import pytest

from experiments.train_public_pneumonia import clean_split_indices, select_balanced_threshold
from src.image_model import PUBLIC_PNEUMONIA_PREPROCESSING, preprocess_image_bytes


def inputs():
    arrays, mapping = {}, {}
    cases = {"train": [(100, 0), (101, 1), (200, 1)], "val": [(200, 1), (201, 0)], "test": [(300, 0), (301, 1)]}
    for split, entries in cases.items():
        images, labels = [], []
        for index, (case, label) in enumerate(entries):
            image = np.full((28, 28), case % 255, dtype=np.uint8)
            image[0, 0] = label
            images.append(image)
            labels.append([label])
            mapping[(split, index)] = f"{'BACTERIA' if label else 'NORMAL'}-{case}-0001"
        arrays[split + "_images"] = np.asarray(images)
        arrays[split + "_labels"] = np.asarray(labels)
    return arrays, mapping


def test_training_excludes_holdout_source_case_and_exact_duplicate():
    arrays, mapping = inputs()
    selected, audit = clean_split_indices(arrays, mapping)
    assert selected["train"].tolist() == [0, 1]
    assert audit["original_source_case_overlap"]["train_val"] == 1
    assert audit["original_exact_image_overlap"]["train_val"] == 1
    assert audit["patient_identity_verified"] is False
    assert audit["splits"]["train"]["removed_for_holdout_case_or_hash"] == 1


def test_conflicting_labels_or_validation_test_overlap_are_refused():
    arrays, mapping = inputs()
    arrays["test_images"][0] = arrays["val_images"][0]
    with pytest.raises(ValueError, match="contradictory"):
        clean_split_indices(arrays, mapping)
    arrays, mapping = inputs()
    mapping[("test", 1)] = "VIRUS-200-0002"
    with pytest.raises(ValueError, match="Validation/test overlap"):
        clean_split_indices(arrays, mapping)


def test_public_preprocessing_reduces_resolution_consistently():
    stream = io.BytesIO()
    Image.new("RGB", (80, 40), (255, 0, 0)).save(stream, "PNG")
    values = preprocess_image_bytes(stream.getvalue(), PUBLIC_PNEUMONIA_PREPROCESSING)
    assert values.shape == (3, 128, 128)
    np.testing.assert_array_equal(values[0], values[1])
    np.testing.assert_array_equal(values[1], values[2])
    assert values.min() >= 0 and values.max() <= 1


def test_balanced_threshold_accounts_for_both_classes_and_ties():
    labels = np.array([0, 0, 1, 1, 1, 1])
    scores = np.array([.2, .4, .3, .6, .8, .8])
    threshold = select_balanced_threshold(labels, scores)
    from src.evaluation import binary_classification_metrics
    got = binary_classification_metrics(labels, scores, threshold)["balanced_accuracy"]
    assert got == max(binary_classification_metrics(labels, scores, candidate)["balanced_accuracy"] for candidate in np.unique(np.r_[.5, scores]))
    with pytest.raises(ValueError):
        select_balanced_threshold(np.zeros(2), np.array([.1, .2]))
