"""Pydantic schemas for coordinator <-> research node operational metadata."""
from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class ResourceSnapshot(BaseModel):
    cpu_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    memory_mb: Optional[float] = Field(default=None, ge=0.0)
    device: str = Field(default="cpu", max_length=64)
    pid: Optional[int] = Field(default=None, ge=1)


class NodeRegisterInput(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    site_name: str = Field(..., min_length=2, max_length=120)
    host: str = Field(default="127.0.0.1", max_length=64)
    port: int = Field(..., ge=1024, le=65535)
    software_version: str = Field(default="2.1.0-phase8.1", max_length=64)
    supported_tasks: List[str] = Field(default_factory=lambda: ["pneumonia"], max_length=16)
    current_model_id: Optional[str] = Field(default=None, max_length=128)
    resources: ResourceSnapshot = Field(default_factory=ResourceSnapshot)


class NodeHeartbeatInput(BaseModel):
    status: str = Field(default="ONLINE", max_length=32)
    current_model_id: Optional[str] = Field(default=None, max_length=128)
    last_error: Optional[str] = Field(default=None, max_length=500)
    resources: ResourceSnapshot = Field(default_factory=ResourceSnapshot)


class NodeActionInput(BaseModel):
    reason: str = Field(default="", max_length=500)
