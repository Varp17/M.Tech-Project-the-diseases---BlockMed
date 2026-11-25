import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src.fhir_client import FhirReadClient, ResearchExport, research_bundle, router, validated_base_url


def capability(version="4.0.1"):
    return {"resourceType": "CapabilityStatement", "fhirVersion": version,
            "rest": [{"mode": "server", "resource": [{"type": "DiagnosticReport"}, {"type": "Observation"}]}]}


def test_read_only_capability_cache_and_explicit_report_read():
    calls = []
    def respond(request):
        calls.append((request.method, request.url.path))
        assert request.headers["authorization"] == "Bearer fixture-token"
        result = capability() if request.url.path.endswith("metadata") else {"resourceType": "DiagnosticReport", "id": "research-1", "status": "preliminary"}
        return httpx.Response(200, json=result)
    client = FhirReadClient("http://127.0.0.1:9999/fhir", "fixture-token", allow_loopback=True, transport=httpx.MockTransport(respond))
    assert client.status()["connected"] is True
    assert client.status()["fhir_version"] == "4.0.1"
    assert calls == [("GET", "/fhir/metadata")]
    assert client.diagnostic_report("research-1")["id"] == "research-1"
    assert calls[-1] == ("GET", "/fhir/DiagnosticReport/research-1")
    assert all(method == "GET" for method, _ in calls)


@pytest.mark.parametrize("response", [
    httpx.Response(200, json=capability("5.0.0")),
    httpx.Response(200, json={"resourceType": "Patient"}),
    httpx.Response(302, headers={"Location": "https://example.com"}),
    httpx.Response(401, json={"detail": "fixture-token-secret"}),
    httpx.Response(200, content=b"x" * (1024 * 1024 + 1), headers={"Content-Type": "application/fhir+json"}),
])
def test_errors_are_bounded_and_do_not_reveal_credentials(response):
    client = FhirReadClient("https://hospital.example/fhir", "fixture-token-secret", transport=httpx.MockTransport(lambda request: response))
    status = client.status()
    assert status["connected"] is False
    assert "fixture-token-secret" not in str(status)
    assert "hospital.example" not in str(status)


def test_configuration_rejects_embedded_credentials_http_remote_and_redirectable_paths():
    for target in ("http://hospital.example/fhir", "https://user:secret@hospital.example/fhir", "https://hospital.example/fhir?token=secret", "http://127.0.0.1:9999/fhir", "https://hospital.example/../fhir"):
        with pytest.raises(ValueError):
            validated_base_url(target)
    assert validated_base_url("http://127.0.0.1:9999/fhir", True).endswith("/fhir/")
    assert FhirReadClient().status()["connected"] is False


def payload(**changes):
    return {"subject_pseudonym": "research-001", "model_id": "model-checkpoint-sha256", "disease": "pneumonia",
            "probability": .7, "data_source": "uploaded_image_research_model", "clinical_use": False, **changes}


def test_offline_fhir_bundle_uses_research_tags_linked_observation_and_no_remote_mutation():
    bundle = research_bundle(ResearchExport(**payload()))
    observation, report = [entry["resource"] for entry in bundle["entry"]]
    assert bundle["type"] == "collection"
    assert report["result"][0]["reference"] == bundle["entry"][0]["fullUrl"]
    assert observation["valueQuantity"]["value"] == 70
    assert report["status"] == observation["status"] == "preliminary"
    assert observation["meta"]["tag"][0]["code"] == "research-only"
    assert "Not a diagnosis" in observation["note"][0]["text"]
    assert "request" not in bundle["entry"][0]


def test_api_rejects_unsupported_payload_and_enforces_report_roles():
    app = FastAPI()
    app.include_router(router)
    role = ["viewer"]
    @app.middleware("http")
    async def principal(request, call_next):
        request.state.principal = {"id": "test", "username": "test", "role": role[0], "authenticated": True}
        return await call_next(request)
    with TestClient(app) as client:
        assert client.get("/api/integrations/fhir/diagnostic-reports/fixture").status_code == 403
        assert client.post("/api/integrations/fhir/research-export", json=payload()).status_code == 403
        role[0] = "researcher"
        assert client.post("/api/integrations/fhir/research-export", json=payload()).status_code == 200
        assert client.post("/api/integrations/fhir/research-export", json=payload(probability=2)).status_code == 422
        assert client.post("/api/integrations/fhir/research-export", json=payload(clinical_use=True)).status_code == 422
        assert client.post("/api/integrations/fhir/research-export", json=payload(url="https://attacker.example")).status_code == 422
