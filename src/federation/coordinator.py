"""FastAPI coordinator router for Phase 8.1 federation node management."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request

from src.auth import require_roles
from src.federation.credential_store import CredentialError
from src.federation.health_monitor import get_federation_health_monitor
from src.federation.node_registry import FederationNodeRegistry, get_federation_registry
from src.federation.schemas import (
    NodeActionInput,
    NodeHeartbeatInput,
    NodeRegisterInput,
)


def create_federation_router(
    registry: Optional[FederationNodeRegistry] = None,
) -> APIRouter:
    api = APIRouter(
        prefix="/api/federation", tags=["Federation coordinator (Phase 8.1)"]
    )

    def reg() -> FederationNodeRegistry:
        return registry if registry is not None else get_federation_registry()

    from src.federation.health_monitor import FederationHealthMonitor

    local = FederationHealthMonitor(registry) if registry else None

    def monitor():
        return local or get_federation_health_monitor()

    @api.post("/nodes/{node_id}/credentials/{action}")
    def credentials(node_id: str, action: str, request: Request):
        principal = require_roles(request, "admin")
        try:
            result = reg().change_credential(
                node_id, action, str(principal["username"])
            )
            monitor().refresh()
            return result
        except (CredentialError, OSError):
            raise HTTPException(503, "CREDENTIAL_STORAGE_UNAVAILABLE") from None

    @api.get("/status")
    def federation_status():
        summary = reg().status_summary()
        summary["health_monitor"] = monitor().status()
        return summary

    @api.get("/nodes")
    def list_nodes(request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return {"items": reg().list_nodes()}

    @api.get("/nodes/{node_id}")
    def get_node(node_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return reg().get_node(node_id)

    @api.get("/nodes/{node_id}/health")
    def get_node_health(node_id: str, request: Request):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        node = reg().get_node(node_id)
        return {
            "node_id": node["node_id"],
            "connection_state": node["connection_state"],
            "heartbeat_age_s": node["heartbeat_age_s"],
            "resources": node["resources"],
            "last_error": node["last_error"],
        }

    @api.post("/invitations", status_code=201)
    def create_invitation(body: dict, request: Request):
        principal = require_roles(request, "admin")
        node_id = str(body.get("node_id", "")).strip()
        ttl = int(body.get("ttl_seconds", 900))
        return reg().create_invitation(
            node_id,
            actor=str(principal["username"]),
            ttl_seconds=ttl,
            display_name=body.get("display_name"),
            location=body.get("location"),
            endpoint_url=body.get("endpoint_url"),
            contact_name=body.get("contact_name"),
            contact_phone=body.get("contact_phone"),
        )

    @api.post("/nodes/register", status_code=201)
    def register_node(
        body: NodeRegisterInput,
        x_enrollment_token: Optional[str] = Header(
            default=None, alias="X-Enrollment-Token"
        ),
    ):
        # Machine registration endpoint: mandatory single-use, node-bound enrollment invitation.
        try:
            result = reg().register_node(
                body, enrollment_token=x_enrollment_token, require_invitation=True
            )
            monitor().refresh()
        except CredentialError:
            raise HTTPException(503, "CREDENTIAL_STORAGE_UNAVAILABLE") from None
        return result

    @api.post("/nodes/{node_id}/heartbeat")
    def node_heartbeat(
        node_id: str,
        body: NodeHeartbeatInput,
        x_node_token: Optional[str] = Header(default=None, alias="X-Node-Token"),
    ):
        # Machine-authenticated heartbeat endpoint (separate from human dashboard sessions).
        try:
            return reg().record_heartbeat(node_id, body, token=x_node_token)
        except (CredentialError, OSError):
            raise HTTPException(503, "CREDENTIAL_RECOVERY_REQUIRED") from None

    @api.post("/nodes/{node_id}/approve")
    def approve_node(node_id: str, body: NodeActionInput, request: Request):
        principal = require_roles(request, "admin")
        return reg().approve_node(
            node_id, actor=str(principal["username"]), reason=body.reason
        )

    @api.post("/nodes/{node_id}/suspend")
    def suspend_node(node_id: str, body: NodeActionInput, request: Request):
        principal = require_roles(request, "admin")
        return reg().suspend_node(
            node_id, actor=str(principal["username"]), reason=body.reason
        )

    @api.post("/nodes/{node_id}/resume")
    def resume_node(node_id: str, body: NodeActionInput, request: Request):
        principal = require_roles(request, "admin")
        return reg().resume_node(
            node_id, actor=str(principal["username"]), reason=body.reason
        )

    @api.get("/events")
    def federation_events(request: Request, limit: int = Query(100, ge=1, le=500)):
        require_roles(request, "admin", "reviewer", "researcher", "viewer")
        return {"items": reg().list_events(limit=limit)}

    return api


router = create_federation_router()
