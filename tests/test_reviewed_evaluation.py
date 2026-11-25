import pytest

from experiments.evaluate_reviewed_predictions import evaluate


def fixtures():
    rows = [{"id": str(i), "revision": 1, "sample_id": str(i), "patient_id": f"patient-{i // 2}",
             "hospital_id": "site-a" if i < 2 else "site-b", "disease": "breast_cancer",
             "source": "dataset_image", "split": "test", "reference_label": i % 2,
             "review_status": "reviewed", "reference_standard": "pathology", "image_sha256": f"{i:064x}"}
            for i in range(4)]
    scores = {"model_id": "model-v1-sha256", "items": [{"annotation_id": str(i), "revision": 1, "image_sha256": f"{i:064x}", "probability": 0.9 if i % 2 else 0.1} for i in range(4)]}
    return {"items": rows}, scores


def test_scores_aggregate_with_patient_cluster_uncertainty():
    manifest, scores = fixtures()
    report = evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)
    assert report["patient_count"] == 2
    assert report["evaluation"]["accuracy"] == 1
    assert report["evaluation"]["confidence_intervals"]["accuracy"] == [1, 1]
    assert report["evaluation"]["confidence_intervals"]["method"] == "patient-cluster percentile bootstrap"
    assert report["clinical_use_validated"] is False
    assert report["by_hospital"]["site-a"]["confidence_intervals"] is None


def test_leakage_and_cherrypicked_predictions_are_rejected():
    manifest, scores = fixtures()
    manifest["items"][1]["split"] = "train"
    with pytest.raises(ValueError, match="Split leakage"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)
    manifest, scores = fixtures()
    scores["items"].pop()
    with pytest.raises(ValueError, match="exactly all"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)


def test_synthetic_labels_cannot_be_used_as_real_evaluation():
    manifest, scores = fixtures()
    for row in manifest["items"]:
        row.update(source="synthetic", reference_standard="simulation")
    with pytest.raises(ValueError, match="No reviewed real-image"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)


def test_normalized_patient_id_cannot_bypass_split_guards():
    manifest, scores = fixtures()
    manifest["items"][1].update(patient_id=" patient-0 ", split="train")
    with pytest.raises(ValueError, match="Split leakage"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)


def test_duplicate_images_and_stale_scores_are_rejected():
    manifest, scores = fixtures()
    manifest["items"][1]["image_sha256"] = manifest["items"][0]["image_sha256"]
    with pytest.raises(ValueError, match="Duplicate image"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)
    manifest, scores = fixtures()
    manifest["items"][0]["revision"] = 2
    with pytest.raises(ValueError, match="revision and image"):
        evaluate(manifest, scores, "breast_cancer", bootstrap_samples=20)
