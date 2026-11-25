"""Explicit, bounded read-only FHIR R4 integration and offline research export.

No patient searches or remote writes run automatically. Configuring an endpoint
does not establish hospital affiliation, consent, or clinical conformance.
"""
from datetime import datetime, timezone
from functools import lru_cache
import ipaddress
import json
import os
import re
import threading
import time
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.auth import require_roles

FHIR_ID = re.compile(r"^[A-Za-z0-9.-]{1,64}$")
MAX_RESPONSE = 1024 * 1024


def validated_base_url(value, allow_loopback=False):
    try:
        parsed = urlsplit(value)
        hostname, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise ValueError("Invalid FHIR endpoint configuration") from exc
    if not hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("FHIR endpoint must omit credentials, query parameters and fragments")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    local = bool(address and address.is_loopback)
    if address and not address.is_global and not (local and allow_loopback):
        raise ValueError("Private numeric FHIR targets require an explicitly permitted loopback fixture")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local and allow_loopback):
        raise ValueError("FHIR requires HTTPS; HTTP is allowed only for an explicitly permitted numeric loopback fixture")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid FHIR endpoint port")
    if any(part in (".", "..") for part in parsed.path.split("/")) or "%" in parsed.path:
        raise ValueError("FHIR base path must be unambiguous")
    return value.rstrip("/") + "/"


class FhirReadClient:
    def __init__(self, base_url=None, token=None, *, allow_loopback=False, transport=None):
        self.base_url, self.token = base_url, token
        self.allow_loopback, self.transport = allow_loopback, transport
        self._cached_status, self._checked_at = None, 0
        self._lock = threading.Lock()

    def _read(self, path):
        base = validated_base_url(self.base_url or "", self.allow_loopback)
        headers = {"Accept": "application/fhir+json"}
        if self.token:
            if "\n" in self.token or "\r" in self.token:
                raise ValueError("Invalid FHIR credential configuration")
            headers["Authorization"] = "Bearer " + self.token
        with httpx.Client(base_url=base, headers=headers, timeout=4, follow_redirects=False,
                          trust_env=False, transport=self.transport) as client:
            with client.stream("GET", path) as response:
                if response.status_code != 200:
                    raise ValueError("FHIR endpoint did not return a successful read response")
                if response.headers.get("content-type", "").split(";")[0].strip() not in {"application/json", "application/fhir+json"}:
                    raise ValueError("FHIR endpoint returned an unsupported content type")
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_RESPONSE:
                        raise ValueError("FHIR response exceeds the one MiB limit")
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError("FHIR endpoint returned an invalid resource")
        return result

    def status(self, *, refresh=False):
        with self._lock:
            if not refresh and self._cached_status is not None and time.monotonic() - self._checked_at < 30:
                return dict(self._cached_status)
            status = {"configured": bool(self.base_url), "connected": False, "read_only": True,
                      "hospital_identity_verified": False, "clinical_use_validated": False,
                      "patient_resources_fetched": False, "fhir_version": None, "resources": []}
            if not self.base_url:
                status["reason"] = "No FHIR service is configured"
            else:
                try:
                    capability = self._read("metadata")
                    version = capability.get("fhirVersion")
                    if capability.get("resourceType") != "CapabilityStatement" or not re.fullmatch(r"4\.0\.\d+", str(version)):
                        raise ValueError("FHIR R4 CapabilityStatement is required")
                    resources = sorted({resource["type"] for rest in capability.get("rest", []) if isinstance(rest, dict) and rest.get("mode") == "server"
                                        for resource in rest.get("resource", []) if isinstance(resource, dict) and isinstance(resource.get("type"), str)})
                    status.update(connected=True, fhir_version=version, resources=resources, reason=None)
                except (ValueError, TypeError, KeyError, httpx.HTTPError):
                    # Never surface endpoint URLs, bearer tokens, response bodies
                    # or exception strings that may contain sensitive data.
                    status["reason"] = "FHIR capability check failed; verify endpoint, credentials, TLS and R4 support"
            self._cached_status, self._checked_at = status, time.monotonic()
            return dict(status)

    def diagnostic_report(self, resource_id):
        if not FHIR_ID.fullmatch(resource_id):
            raise ValueError("Invalid FHIR resource identifier")
        status = self.status()
        if not status["connected"] or "DiagnosticReport" not in status["resources"]:
            raise ValueError("A verified R4 DiagnosticReport endpoint is unavailable")
        report = self._read("DiagnosticReport/" + resource_id)
        if report.get("resourceType") != "DiagnosticReport" or report.get("id") != resource_id:
            raise ValueError("FHIR resource type or identity does not match the request")
        return report


@lru_cache(maxsize=4)
def _cached_client(base_url, token, allow_loopback):
    return FhirReadClient(base_url, token, allow_loopback=allow_loopback)


def configured_client():
    return _cached_client(os.environ.get("BLOCKMED_FHIR_BASE_URL"), os.environ.get("BLOCKMED_FHIR_BEARER_TOKEN"),
                          os.environ.get("BLOCKMED_FHIR_ALLOW_LOOPBACK") == "1")


class ResearchExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_pseudonym: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    model_id: str = Field(min_length=8, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")
    disease: Literal["breast_cancer", "tuberculosis", "pneumonia", "melanoma"]
    probability: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    data_source: Literal["synthetic_gaussian_features", "uploaded_image_research_model"]
    clinical_use: Literal[False]


def research_bundle(body: ResearchExport):
    now = datetime.now(timezone.utc).isoformat()
    observation_id, report_id = str(uuid4()), str(uuid4())
    observation_url = "urn:uuid:" + observation_id
    tags = {"tag": [{"system": "urn:blockmed:research", "code": "research-only", "display": "Not clinically validated"}]}
    subject = {"identifier": {"system": "urn:blockmed:research-subject", "value": body.subject_pseudonym}}
    observation = {"resourceType": "Observation", "id": observation_id, "meta": tags,
                   "status": "preliminary", "code": {"text": "Uncalibrated research reference-class-1 model score"},
                   "subject": subject, "effectiveDateTime": now,
                   "valueQuantity": {"value": body.probability * 100, "unit": "%", "system": "http://unitsofmeasure.org", "code": "%"},
                   "extension": [{"url": "urn:blockmed:model-id", "valueString": body.model_id},
                                 {"url": "urn:blockmed:source", "valueString": body.data_source},
                                 {"url": "urn:blockmed:target", "valueString": body.disease}],
                   "note": [{"text": "Operator-supplied research score. Not a diagnosis, calibrated probability of disease, or evidence of consent."}]}
    report = {"resourceType": "DiagnosticReport", "id": report_id, "meta": tags, "status": "preliminary",
              "code": {"text": "BlockMed offline research model output"}, "subject": subject, "issued": now,
              "result": [{"reference": observation_url}],
              "conclusion": "Research-only export; no clinical interpretation or remote submission has been performed."}
    return {"resourceType": "Bundle", "type": "collection", "timestamp": now,
            "entry": [{"fullUrl": observation_url, "resource": observation}, {"fullUrl": "urn:uuid:" + report_id, "resource": report}]}


router = APIRouter(prefix="/api/integrations/fhir", tags=["Read-only FHIR research integration"])


@router.get("/status")
def fhir_status(request: Request):
    require_roles(request, "admin", "reviewer", "researcher", "viewer")
    return configured_client().status()


@router.get("/diagnostic-reports/{resource_id}")
def read_diagnostic_report(resource_id: str, request: Request):
    require_roles(request, "admin", "reviewer")
    if not FHIR_ID.fullmatch(resource_id):
        raise HTTPException(400, "Invalid FHIR resource identifier")
    try:
        return configured_client().diagnostic_report(resource_id)
    except (ValueError, TypeError, KeyError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Configured FHIR report read is unavailable; no remote data was changed") from exc


@router.post("/research-export")
def export_research(body: ResearchExport, request: Request):
    require_roles(request, "admin", "reviewer", "researcher")
    return research_bundle(body)
