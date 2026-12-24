"""Hospital-private encrypted off-chain storage for Phase 2.

Raw patient images and metadata are stored encrypted inside the owning
hospital's vault directory using Windows DPAPI (reusing the repository's
zero-dependency credential helper). Cross-hospital reads are denied.
Only a SHA-256 integrity proof and record ID are exposed for on-chain audit.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from src.federation.credential_store import _dpapi


class HospitalVault:
    """Per-hospital encrypted blob store with strict hospital isolation."""

    def __init__(self, vault_root: Path | str, hospital_id: str):
        clean_hospital = (hospital_id or "").strip()
        if not clean_hospital:
            raise ValueError("hospital_id is required")
        self.hospital_id = clean_hospital
        self.root = Path(vault_root).resolve() / clean_hospital
        self.root.mkdir(parents=True, exist_ok=True)

    def _paths(self, record_id: str) -> tuple[Path, Path]:
        clean = (record_id or "").strip()
        if not clean or "/" in clean or "\\" in clean or ".." in clean:
            raise ValueError("Invalid record_id")
        return self.root / f"{clean}.enc", self.root / f"{clean}.meta.json"

    def store(self, *, record_id: str, image_bytes: bytes, metadata: dict[str, Any]) -> dict[str, Any]:
        """Encrypt and save image + metadata privately for this hospital."""
        enc_path, meta_path = self._paths(record_id)
        payload = json.dumps(
            {
                "hospital_id": self.hospital_id,
                "record_id": record_id,
                "metadata": metadata,
            },
            sort_keys=True,
        ).encode("utf-8")
        blob = len(payload).to_bytes(4, "big") + payload + image_bytes
        ciphertext = _dpapi(blob, decrypt=False)

        enc_path.write_bytes(ciphertext)
        proof_hash = hashlib.sha256(image_bytes + payload).hexdigest()
        index_entry = {
            "record_id": record_id,
            "hospital_id": self.hospital_id,
            "proof_hash": proof_hash,
            "encrypted": True,
            "encryption": "windows-dpapi",
        }
        meta_path.write_text(json.dumps(index_entry), encoding="utf-8")
        return index_entry

    def read(self, *, record_id: str, requesting_hospital_id: str) -> tuple[bytes, dict[str, Any]]:
        """Decrypt a record only if requesting_hospital_id matches owner."""
        if requesting_hospital_id != self.hospital_id:
            raise PermissionError(
                f"Access denied: hospital '{requesting_hospital_id}' cannot read '{self.hospital_id}' records"
            )
        enc_path, _ = self._paths(record_id)
        if not enc_path.exists():
            raise FileNotFoundError(f"Record '{record_id}' not found")
        blob = _dpapi(enc_path.read_bytes(), decrypt=True)
        meta_len = int.from_bytes(blob[:4], "big")
        parsed = json.loads(blob[4 : 4 + meta_len].decode("utf-8"))
        image_bytes = blob[4 + meta_len :]
        return image_bytes, parsed["metadata"]
