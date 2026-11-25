from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from src.annotations import AnnotationInput, AnnotationStore, create_annotation_router


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(create_annotation_router(AnnotationStore(tmp_path / "annotations.sqlite3")))
    with TestClient(app) as client:
        yield client


def sample(**changes):
    return {
        "sample_id": "slide-001", "patient_id": "pseudonym-001", "hospital_id": "site-a",
        "disease": "breast_cancer", "source": "dataset_image", "split": "train",
        "reference_label": 1, "review_status": "reviewed", "reference_standard": "pathology",
        "image_sha256": "a" * 64, **changes,
    }


def test_annotation_survives_reopen_and_tracks_revisions(tmp_path):
    path = tmp_path / "db.sqlite3"
    first = AnnotationStore(path).save(AnnotationInput(**sample()))
    store = AnnotationStore(path)
    assert store.get(first["id"]) == first
    second = store.save(AnnotationInput(**sample(notes="Second observer reviewed")), first["id"], 1)
    assert second["revision"] == 2
    assert second["created_at"] == first["created_at"]
    assert len(store.history(first["id"])["items"]) == 2
    assert store.export()["items"][0]["notes"] == "Second observer reviewed"


def test_api_rejects_stale_edits_duplicate_and_split_leakage(client):
    first = client.post("/api/annotations", json=sample()).json()
    assert client.post("/api/annotations", json=sample()).status_code == 409
    assert client.post("/api/annotations", json=sample(sample_id="slide-002", split="test", image_sha256="b" * 64)).status_code == 409
    assert client.post("/api/annotations", json=sample(sample_id="slide-003", patient_id="another", split="test")).status_code == 409
    url = f"/api/annotations/{first['id']}"
    assert client.put(url, json={**sample(), "revision": 1, "notes": "revised"}).status_code == 200
    assert client.put(url, json={**sample(), "revision": 1}).status_code == 409
    assert client.delete(url, params={"revision": 1}).status_code == 409
    assert client.delete(url, params={"revision": 2}).status_code == 200
    assert client.get(url).status_code == 404
    assert client.get(url + "/history").json()["items"][-1]["operation"] == "delete"


def test_drafts_not_exported_and_invalid_review_rejected(client):
    assert client.post("/api/annotations", json=sample(review_status="draft", reference_label=None)).status_code == 201
    assert client.get("/api/annotations/export").json()["total"] == 0
    for changes in (
        {"reference_label": None}, {"reference_label": True}, {"reference_label": 2},
        {"reference_standard": "unverified"}, {"image_sha256": None},
        {"source": "synthetic", "reference_standard": "pathology"},
    ):
        assert client.post("/api/annotations", json=sample(**changes)).status_code == 422
    assert client.get("/api/annotations?limit=0").status_code == 422
    assert client.get("/api/annotations?offset=-1").status_code == 422


def test_concurrent_patient_split_assignment_is_atomic(tmp_path):
    store = AnnotationStore(tmp_path / "annotations.sqlite3")

    def write(split):
        try:
            return store.save(AnnotationInput(**sample(sample_id=split, split=split, image_sha256=("b" if split == "test" else "c") * 64)))
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ["train", "test"]))
    assert sum(isinstance(result, dict) for result in results) == 1
    conflict = next(result for result in results if not isinstance(result, dict))
    assert isinstance(conflict, HTTPException) and conflict.status_code == 409
    assert store.list()["total"] == 1


def test_reviewed_split_anchors_survive_edits_deletion_and_reopen(tmp_path):
    path = tmp_path / "annotations.sqlite3"
    store = AnnotationStore(path)
    record = store.save(AnnotationInput(**sample()))
    with pytest.raises(HTTPException) as exc:
        store.save(AnnotationInput(**sample(split="test")), record["id"], 1)
    assert exc.value.status_code == 409
    store.delete(record["id"], 1)
    with pytest.raises(HTTPException) as exc:
        AnnotationStore(path).save(AnnotationInput(**sample(split="validation")))
    assert exc.value.status_code == 409


def test_image_cannot_have_conflicting_patient_or_duplicate_disease(client):
    assert client.post("/api/annotations", json=sample()).status_code == 201
    assert client.post("/api/annotations", json=sample(sample_id="another")).status_code == 409
    assert client.post("/api/annotations", json=sample(sample_id="another", patient_id="another", disease="melanoma")).status_code == 409
