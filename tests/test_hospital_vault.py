"""Unit tests for Phase 2 hospital-private encrypted storage."""

import pytest

from src.hospital_vault import HospitalVault


def test_store_and_read_roundtrip_is_encrypted_at_rest(tmp_path):
    vault = HospitalVault(tmp_path, "site-a")
    secret_image = b"\x89PNG-fake-xray-bytes-secret"
    secret_meta = {"patient_pseudonym": "SUBJ-101", "modality": "pulmonary"}

    proof = vault.store(record_id="rec-1", image_bytes=secret_image, metadata=secret_meta)
    assert proof["encrypted"] is True
    assert proof["encryption"] == "windows-dpapi"
    assert proof["hospital_id"] == "site-a"
    assert len(proof["proof_hash"]) == 64

    raw_on_disk = (tmp_path / "site-a" / "rec-1.enc").read_bytes()
    assert b"SUBJ-101" not in raw_on_disk
    assert secret_image not in raw_on_disk

    img, meta = vault.read(record_id="rec-1", requesting_hospital_id="site-a")
    assert img == secret_image
    assert meta == secret_meta


def test_cross_hospital_access_is_denied(tmp_path):
    vault = HospitalVault(tmp_path, "site-a")
    vault.store(record_id="rec-2", image_bytes=b"img", metadata={"note": "private"})

    with pytest.raises(PermissionError, match="Access denied"):
        vault.read(record_id="rec-2", requesting_hospital_id="site-b")
