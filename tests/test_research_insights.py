import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from fastapi import FastAPI

from src import research_insights as insights


def test_public_gallery_pagination_and_labels(monkeypatch):
    sample = {
        "train_images": np.zeros((3, 28, 28, 3), dtype=np.uint8),
        "train_labels": np.array([[0], [4], [6]]),
    }
    monkeypatch.setattr(insights, "load_public_dataset", lambda key: sample)
    app = FastAPI()
    app.include_router(insights.router)
    client = TestClient(app)
    result = client.get("/api/research/public-images?dataset=dermamnist&split=train&offset=1&limit=1")
    assert result.status_code == 200
    data = result.json()
    assert data["total"] == 3
    assert data["items"][0]["label"] == "mel"
    assert data["items"][0]["image"].startswith("data:image/png;base64,")
    assert client.get("/api/research/public-images?dataset=missing").status_code == 400
    assert client.get("/api/research/public-images?limit=0").status_code == 422
    assert client.get("/api/research/public-images?offset=9").json()["items"] == []


def test_missing_public_dataset(monkeypatch, tmp_path):
    monkeypatch.setattr(insights, "ROOT", tmp_path)
    insights.load_public_dataset.cache_clear()
    with pytest.raises(HTTPException) as error:
        insights.public_images("dermamnist", "train", 0, 1)
    assert error.value.status_code == 404
    insights.load_public_dataset.cache_clear()


def test_real_public_split_is_browsable():
    path = insights.ROOT / insights.DATASETS["pneumoniamnist"]["path"]
    if not path.exists():
        pytest.skip("Public benchmark is not installed")
    result = insights.public_images("pneumoniamnist", "test", 0, 2)
    assert result["total"] > 0
    assert len(result["items"]) == 2
