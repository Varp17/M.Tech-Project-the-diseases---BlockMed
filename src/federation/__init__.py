"""BlockMed Phase 8.1: Independent Local Hospital Research Nodes & Federation Infrastructure."""
from src.federation.configuration import DEFAULT_NODES, FederationNodeConfig, ensure_node_directories
from src.federation.node_registry import FederationNodeRegistry, get_federation_registry
from src.federation.coordinator import create_federation_router, router

__all__ = [
    "DEFAULT_NODES",
    "FederationNodeConfig",
    "ensure_node_directories",
    "FederationNodeRegistry",
    "get_federation_registry",
    "create_federation_router",
    "router",
]
