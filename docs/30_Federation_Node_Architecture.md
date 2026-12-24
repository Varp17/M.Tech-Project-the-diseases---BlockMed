# 30. Federation Node Architecture (Phase 8.1)

## Topology
```text
             BlockMed Dashboard (React)
                        │
         Federation Coordinator (FastAPI :8000)
                        │
       ┌────────────────┼────────────────┐
       │                │                │
Research Site A   Research Site B  Research Site C
   (127.0.0.1:8101) (127.0.0.1:8102) (127.0.0.1:8103)
   data/federation/ data/federation/ data/federation/
     site_a/          site_b/          site_c/
```

## Components
- `src/federation/configuration.py`: `FederationNodeConfig`, `DEFAULT_NODES`, `ensure_node_directories()` creating isolated `database/`, `datasets/`, `models/`, `checkpoints/`, and `logs/` folders per site.
- `src/federation/schemas.py`: Pydantic models (`NodeRegisterInput`, `NodeHeartbeatInput`, `NodeActionInput`, `ResourceSnapshot`) carrying **operational metadata only** (no raw images, medical records, or patient identifiers).
- `src/federation/node_registry.py`: SQLite-backed `FederationNodeRegistry` storing `federation_nodes` and append-only `federation_events`. Machine tokens are generated with `secrets.token_urlsafe(32)` and stored **only** as SHA-256 hashes (`token_sha256`).
- `src/federation/coordinator.py`: FastAPI router under `/api/federation/*`, wired into `src/server.py`.
- `src/federation/node.py`: Lightweight independent OS-process daemon (no PyTorch import) that registers with the coordinator, persists its machine token locally in `database/node_token.json`, writes `database/node.pid`, and sends periodic loopback HTTP heartbeats.
- Launchers: `START_FEDERATION.bat`, `STOP_FEDERATION.bat`, `VERIFY_FEDERATION.bat`.
- Dashboard: `frontend/src/components/FederationCenter.jsx` and `Federation coordinator` row in `frontend/src/health.js`, strictly separated from the synthetic 10-site simulator.

## Scope & Limitations
- Separate local processes and directories establish a local **research topology** only; they do not provide production-grade hospital isolation.
- Distributed image training, federated weight aggregation, and global model distribution are deferred to Phases 8.2+.
