"""User-scoped Windows DPAPI for the local, single-account research deployment."""

from __future__ import annotations

import ctypes as ct
import hashlib
import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path


class CredentialError(RuntimeError):
    pass


class _Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]


def _dpapi(data: bytes, *, decrypt=False) -> bytes:
    if os.name != "nt":
        raise CredentialError("CREDENTIAL_STORAGE_UNAVAILABLE")
    try:
        source = _Blob(len(data), ct.cast(ct.c_char_p(data), ct.c_void_p))
        output = _Blob()
        api = ct.WinDLL("crypt32")
        call = api.CryptUnprotectData if decrypt else api.CryptProtectData
        # CRYPTPROTECT_UI_FORBIDDEN, current user scope.
        if not call(ct.byref(source), None, None, None, None, 1, ct.byref(output)):
            raise CredentialError(
                "CREDENTIAL_INVALID" if decrypt else "CREDENTIAL_STORAGE_UNAVAILABLE"
            )
        try:
            return ct.string_at(output.data, output.size)
        finally:
            ct.WinDLL("kernel32").LocalFree(ct.c_void_p(output.data))
    except OSError:
        raise CredentialError("CREDENTIAL_STORAGE_UNAVAILABLE") from None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class FederationCredentialStore:
    def __init__(self, directory):
        self.root = Path(directory).resolve()

    def path(self, node, purpose):
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", node) or not re.fullmatch(
            r"enrollment|hospital|callback-[a-f0-9]{64}|pending-[a-f0-9]{64}", purpose
        ):
            raise CredentialError("CREDENTIAL_INVALID")
        return self.root / (digest(node) + "." + purpose + ".dpapi")

    def verify_storage_available(self):
        return _dpapi(_dpapi(b"BlockMed"), decrypt=True) == b"BlockMed"

    def _decode(self, node, purpose, blob):
        try:
            record = json.loads(_dpapi(blob, decrypt=True))
            if (record["node"], record["purpose"], record["format"]) != (
                node,
                purpose,
                1,
            ):
                raise ValueError
            if not isinstance(record["value"], str) or not record["value"]:
                raise ValueError
            return record
        except (ValueError, KeyError, TypeError):
            raise CredentialError("CREDENTIAL_INVALID") from None

    def save(self, node, purpose, value):
        path = self.path(node, purpose)
        payload = json.dumps(
            dict(
                node=node,
                purpose=purpose,
                format=1,
                value=value,
                updated_at=datetime.now(timezone.utc).isoformat(),
            )
        ).encode()
        protected = _dpapi(payload)
        try:
            self.root.mkdir(exist_ok=True, parents=True)
            stream = tempfile.NamedTemporaryFile(dir=self.root, delete=False)
            tmp = Path(stream.name)
            try:
                with stream:
                    stream.write(protected)
                    stream.flush()
                    os.fsync(stream.fileno())
                if self._decode(node, purpose, tmp.read_bytes())["value"] != value:
                    raise CredentialError("CREDENTIAL_INVALID")
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        except OSError:
            raise CredentialError("CREDENTIAL_STORAGE_UNAVAILABLE") from None

    def load(self, node, purpose):
        path = self.path(node, purpose)
        try:
            return self._decode(node, purpose, path.read_bytes())["value"]
        except FileNotFoundError:
            return None
        except OSError:
            raise CredentialError("CREDENTIAL_STORAGE_UNAVAILABLE") from None

    def rotation_bundle(self, node, offer):
        key = offer["version"]
        purpose = "pending-" + key
        self.path(node, purpose)
        value = self._decode(node, purpose, bytes.fromhex(offer["protected"]))["value"]
        if digest(json.loads(value)[0]) != key:
            raise CredentialError("CREDENTIAL_INVALID")
        return value

    def metadata(self, node, purpose):
        data = self._decode(node, purpose, self.path(node, purpose).read_bytes())
        data.pop("value")
        return data

    def delete(self, node, purpose):
        self.path(node, purpose).unlink(missing_ok=True)

    def migrate(self, node, purpose, legacy, validate):
        target = self.path(node, purpose)
        legacy = Path(legacy)
        if not legacy.exists():
            return self.load(node, purpose)
        if legacy.parent.resolve() != self.root or legacy.is_symlink():
            raise CredentialError("CREDENTIAL_INVALID")
        try:
            data = json.loads(legacy.read_bytes())
            value = data["node_token"]
            if (
                data["node_id"] != node
                or not isinstance(value, str)
                or not value
                or not validate(value)
            ):
                raise CredentialError("CREDENTIAL_RECOVERY_REQUIRED")
            if not target.exists():
                self.save(node, purpose, value)
            recovered = self.load(node, purpose)
            if not recovered or not secrets.compare_digest(recovered, value):
                raise CredentialError("CREDENTIAL_RECOVERY_REQUIRED")
            legacy.unlink()
            return value
        except (KeyError, ValueError, TypeError, OSError):
            raise CredentialError("CREDENTIAL_RECOVERY_REQUIRED") from None
