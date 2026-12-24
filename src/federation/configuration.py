"""Configuration and storage layout for independent local research nodes."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List

DEFAULT_FEDERATION_ROOT = Path(__file__).resolve().parents[2] / "data" / "federation"
DEFAULT_COORDINATOR_URL = "http://127.0.0.1:8000"
DEFAULT_HEARTBEAT_INTERVAL_S = 10.0
DEFAULT_STALE_THRESHOLD_S = 30.0
DEFAULT_OFFLINE_THRESHOLD_S = 60.0
SOFTWARE_VERSION = "2.1.0-phase8.1"


@dataclass(frozen=True)
class FederationNodeConfig:
    node_id: str
    site_name: str
    host: str
    port: int
    storage_dir: Path
    coordinator_url: str = DEFAULT_COORDINATOR_URL
    supported_tasks: List[str] = field(default_factory=lambda: ["pneumonia"])
    heartbeat_interval_s: float = DEFAULT_HEARTBEAT_INTERVAL_S
    software_version: str = SOFTWARE_VERSION


DEFAULT_NODES: List[FederationNodeConfig] = [
    FederationNodeConfig(
        node_id="research-site-a",
        site_name="Research Site A (Local Fictional)",
        host="127.0.0.1",
        port=8101,
        storage_dir=DEFAULT_FEDERATION_ROOT / "site_a",
    ),
    FederationNodeConfig(
        node_id="research-site-b",
        site_name="Research Site B (Local Fictional)",
        host="127.0.0.1",
        port=8102,
        storage_dir=DEFAULT_FEDERATION_ROOT / "site_b",
    ),
    FederationNodeConfig(
        node_id="research-site-c",
        site_name="Research Site C (Local Fictional)",
        host="127.0.0.1",
        port=8103,
        storage_dir=DEFAULT_FEDERATION_ROOT / "site_c",
    ),
]


def ensure_node_directories(base_dir: Path) -> dict[str, Path]:
    """Create isolated hospital-local subdirectories (database/datasets/models/checkpoints/logs)."""
    base = Path(base_dir).resolve()
    subdirs = {
        name: base / name
        for name in ("database", "datasets", "models", "checkpoints", "logs")
    }
    for path in subdirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return subdirs
