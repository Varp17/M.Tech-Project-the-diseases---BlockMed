"""Tests for local research image intake: public images, validation, duplicates, restart persistence, and RBAC."""

import io
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from src.auth import AuthStore, AuthenticationMiddleware, create_auth_router
from src.image_intake import ImageIntakeStore, create_intake_router
from src.request_limits import RequestBodyLimitMiddleware
from src.server import app as main_app


ORIGIN = "http://127.0.0.1"
PASSWORD = "fixture-only long password 123!"
PUBLIC_NPZ = Path(__file__).resolve().parents[1] / "data" / "public_benchmarks" / "pneumoniamnist" / "pneumoniamnist.npz"


def public_pneumonia_png(index: int = 0) -> bytes:
    with np.load(PUBLIC_NPZ) as data:
        arr = data["train_images"][index]
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def make_png(size=(32, 32), color=(40, 90, 140), *, exif_note: str | None = None, fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    if exif_note and fmt == "JPEG":
        exif = Image.Exif()
        exif[0x010E] = exif_note
        img.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def intake_form(
    *,
    modality="pulmonary",
    disease="pneumonia",
    patient_id="subj-pneum-001",
    hospital_id="site-a",
    source="dataset_image",
    split="train",
    dataset_name="PneumoniaMNIST",
    notes="Public test image intake",
):
    return {
        "modality": modality,
        "disease": disease,
        "patient_id": patient_id,
        "hospital_id": hospital_id,
        "source": source,
        "split": split,
        "dataset_name": dataset_name,
        "notes": notes,
    }


def make_auth_intake_app(tmp_path):
    auth_store = AuthStore(tmp_path / "auth.sqlite3")
    intake_store = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware)
    app.add_middleware(AuthenticationMiddleware, store=auth_store, enabled=True)
    app.include_router(create_auth_router(store=auth_store, enabled=True))
    app.include_router(create_intake_router(intake_store))
    return app, auth_store, intake_store


def client_for(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("127.0.0.1", 40000))


def test_public_test_image_intake_persists_pending_review_with_provenance_across_restart(tmp_path):
    db_path = tmp_path / "blockmed.sqlite3"
    storage_dir = tmp_path / "intake_imgs"
    app1 = FastAPI()
    app1.include_router(create_intake_router(ImageIntakeStore(db_path, storage_dir)))

    png_bytes = public_pneumonia_png(0)
    with TestClient(app1) as client:
        res = client.post(
            "/api/intake/images",
            files={"file": ("pneum_test_0.png", png_bytes, "image/png")},
            data=intake_form(),
        )
        assert res.status_code == 201, res.text
        created = res.json()
        assert created["review_status"] == "pending_review"
        assert created["training_eligible"] is False
        assert created["inference_only"] is False
        assert created["intake_scope"] == "research_dataset_intake"
        assert created["width"] == 28 and created["height"] == 28
        assert created["exif_stripped"] is True
        assert created["provenance"]["training_eligible"] is False
        assert created["provenance"]["review_required_before_training"] is True
        assert created["provenance"]["inference_only_excluded"] is True
        assert (storage_dir / created["stored_filename"]).is_file()

    # Re-open a fresh store/app instance to verify restart persistence and post-restart guards.
    app2 = FastAPI()
    app2.include_router(create_intake_router(ImageIntakeStore(db_path, storage_dir)))
    with TestClient(app2) as client2:
        listed = client2.get("/api/intake/images")
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        assert body["summary"]["pending_review"] == 1
        assert body["summary"]["training_eligible"] == 0
        assert body["items"][0]["id"] == created["id"]

        fetched_img = client2.get(f"/api/intake/images/{created['id']}/image")
        assert fetched_img.status_code == 200
        assert fetched_img.headers["content-type"] == "image/png"

        # Exact duplicate rejected after restart
        dup = client2.post(
            "/api/intake/images",
            files={"file": ("pneum_test_0_copy.png", png_bytes, "image/png")},
            data=intake_form(patient_id="subj-pneum-002"),
        )
        assert dup.status_code == 409


def test_intake_validates_content_dimensions_size_exif_and_duplicates(tmp_path):
    store = ImageIntakeStore(tmp_path / "blockmed.sqlite3", tmp_path / "intake_imgs")
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware)
    app.include_router(create_intake_router(store))

    with TestClient(app) as client:
        # 1. Empty upload -> 400
        assert client.post(
            "/api/intake/images",
            files={"file": ("empty.png", b"", "image/png")},
            data=intake_form(),
        ).status_code == 400

        # 2. Non-image garbage -> 400
        assert client.post(
            "/api/intake/images",
            files={"file": ("bad.png", b"not a valid image stream", "image/png")},
            data=intake_form(),
        ).status_code == 400

        # 3. Unsupported format (BMP) -> 415
        bmp_bytes = make_png((32, 32), fmt="BMP")
        assert client.post(
            "/api/intake/images",
            files={"file": ("scan.bmp", bmp_bytes, "image/bmp")},
            data=intake_form(),
        ).status_code == 415

        # 4. Tiny dimensions (8x8) -> 400
        tiny_bytes = make_png((8, 8))
        assert client.post(
            "/api/intake/images",
            files={"file": ("tiny.png", tiny_bytes, "image/png")},
            data=intake_form(),
        ).status_code == 400

        # 5. Oversized payload (> 11 MiB middleware limit) -> 413
        oversized = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (11 * 1024 * 1024 + 100))
        assert client.post(
            "/api/intake/images",
            files={"file": ("huge.png", oversized, "image/png")},
            data=intake_form(),
        ).status_code == 413

        # 6. Modality/disease mismatch -> 422
        valid_png = make_png((32, 32), (10, 20, 30))
        assert client.post(
            "/api/intake/images",
            files={"file": ("valid.png", valid_png, "image/png")},
            data=intake_form(modality="pulmonary", disease="melanoma"),
        ).status_code == 422

        # 7. EXIF stripped on stored image + pixel duplicate rejected even if re-encoded as WebP
        jpeg_with_exif = make_png((40, 40), (120, 120, 120), exif_note="Confidential Name", fmt="JPEG")
        res = client.post(
            "/api/intake/images",
            files={"file": ("patient_scan.jpg", jpeg_with_exif, "image/jpeg")},
            data=intake_form(patient_id="subj-exif-1", disease="tuberculosis"),
        )
        assert res.status_code == 201, res.text
        created = res.json()
        stored_bytes = client.get(f"/api/intake/images/{created['id']}/image").content
        with Image.open(io.BytesIO(stored_bytes)) as stored_img:
            assert len(stored_img.getexif()) == 0

        # Re-encode lossless WebP of a PNG to test pixel_sha256 duplicate guard
        png_a = make_png((36, 36), (55, 77, 99), fmt="PNG")
        res_a = client.post(
            "/api/intake/images",
            files={"file": ("sample_a.png", png_a, "image/png")},
            data=intake_form(patient_id="subj-pixel-1"),
        )
        assert res_a.status_code == 201

        webp_same_pixels = make_png((36, 36), (55, 77, 99), fmt="WEBP")
        # Force lossless WebP so pixels are exact even though file bytes differ
        buf_webp = io.BytesIO()
        Image.new("RGB", (36, 36), (55, 77, 99)).save(buf_webp, format="WEBP", lossless=True)
        res_dup_pixel = client.post(
            "/api/intake/images",
            files={"file": ("sample_a.webp", buf_webp.getvalue(), "image/webp")},
            data=intake_form(patient_id="subj-pixel-2"),
        )
        assert res_dup_pixel.status_code == 409

        # 8. Split leakage guard for same patient pseudonym
        png_b = make_png((36, 36), (11, 22, 33), fmt="PNG")
        res_split_conflict = client.post(
            "/api/intake/images",
            files={"file": ("sample_b.png", png_b, "image/png")},
            data=intake_form(patient_id="subj-pixel-1", split="test"),
        )
        assert res_split_conflict.status_code == 409


def test_inference_only_upload_stays_out_of_intake_and_training():
    png_bytes = public_pneumonia_png(1)
    with TestClient(main_app) as client:
        before = client.get("/api/intake/images").json()["total"]
        status_before = client.get("/api/status").json()

        res = client.post(
            "/api/predict-image",
            files={"file": ("inspect_only.png", png_bytes, "image/png")},
            data={"modality": "pulmonary", "disease": "pneumonia"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["intake_persisted"] is False
        assert body["training_eligible"] is False
        assert body["intake_scope"] == "inference_only"
        assert body["provenance"]["intake_persisted"] is False
        assert body["provenance"]["training_eligible"] is False

        after = client.get("/api/intake/images").json()["total"]
        status_after = client.get("/api/status").json()
        assert after == before
        assert status_after["daemon"]["total_cycles_completed"] == status_before["daemon"]["total_cycles_completed"]
        assert status_after["model_round"] == status_before["model_round"]


def test_intake_enforces_authentication_csrf_and_role_restrictions(tmp_path):
    app, auth_store, _ = make_auth_intake_app(tmp_path)
    png_1 = public_pneumonia_png(2)
    png_2 = public_pneumonia_png(3)

    with client_for(app) as anon:
        assert anon.get("/api/intake/images").status_code == 401
        assert anon.post(
            "/api/intake/images",
            files={"file": ("p.png", png_1, "image/png")},
            data=intake_form(),
        ).status_code == 401

        setup_res = anon.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        assert setup_res.status_code == 201
        admin_csrf = setup_res.json()["csrf_token"]

        # Missing CSRF rejected
        assert anon.post(
            "/api/intake/images",
            files={"file": ("p.png", png_1, "image/png")},
            data=intake_form(),
        ).status_code == 403

        # Admin can ingest
        ok_admin = anon.post(
            "/api/intake/images",
            files={"file": ("p1.png", png_1, "image/png")},
            data=intake_form(patient_id="subj-role-1"),
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert ok_admin.status_code == 201
        assert ok_admin.json()["submitted_by"]["username"] == "admin"
        assert ok_admin.json()["submitted_by"]["authenticated"] is True

    # Viewer can read but cannot submit intake images
    auth_store.create_user("viewer1", PASSWORD, "viewer")
    with client_for(app) as viewer:
        login = viewer.post("/api/auth/login", json={"username": "viewer1", "password": PASSWORD})
        assert login.status_code == 200
        viewer.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        assert viewer.get("/api/intake/images").status_code == 200
        assert viewer.post(
            "/api/intake/images",
            files={"file": ("p2.png", png_2, "image/png")},
            data=intake_form(patient_id="subj-role-2"),
        ).status_code == 403

    # Researcher can submit intake images and provenance records server identity
    auth_store.create_user("researcher1", PASSWORD, "researcher")
    with client_for(app) as researcher:
        login = researcher.post("/api/auth/login", json={"username": "researcher1", "password": PASSWORD})
        assert login.status_code == 200
        researcher.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        res_r = researcher.post(
            "/api/intake/images",
            files={"file": ("p2.png", png_2, "image/png")},
            data=intake_form(patient_id="subj-role-3"),
        )
        assert res_r.status_code == 201
        assert res_r.json()["submitted_by"]["username"] == "researcher1"
        assert res_r.json()["submitted_by"]["role"] == "researcher"
        assert res_r.json()["review_status"] == "pending_review"
        assert res_r.json()["training_eligible"] is False
