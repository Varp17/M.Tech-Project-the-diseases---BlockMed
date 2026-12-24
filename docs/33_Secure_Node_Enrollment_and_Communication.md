# 33. Secure Node Enrollment and Bidirectional Communication (Phase 8.1.2)

## Implemented Components
- **Enrollment Invitations (`src/federation/node_registry.py`, `src/federation/coordinator.py`)**:
  - Added `federation_invitations` SQLite table storing SHA-256 token digests (`token_sha256`), `node_id` binding, `expires_at`, `used_at`, and `revoked_at`.
  - Admin-only `POST /api/federation/invitations` issues a single-use, short-lived, node-bound enrollment token returned once.
  - `POST /api/federation/nodes/register` validates `X-Enrollment-Token` when supplied (checking validity, `node_id` binding, revocation, single-use redemption, and expiration).
- **Independent Listening Node Server (`src/federation/node_server.py`)**:
  - Lightweight `ThreadingHTTPServer` bound to loopback (`127.0.0.1:<port>`, no PyTorch import).
  - Exposes `X-Node-Token` authenticated `GET /node/health`, `/node/status`, `/node/capabilities`, and `/node/version`.
- **Bidirectional Node Client (`src/federation/node_client.py`)**:
  - `query_node_health()` enforces loopback-only hosts (`127.0.0.1` / `localhost`), sends `X-Node-Token` with bounded timeout, verifies returned `node_id` matches expected identity, and records measured round-trip latency in ms.
- **Test Isolation Fix (`tests/test_federation_nodes.py`)**:
  - Updated test env vars to match the application (`BLOCKMED_AUTH_DB_PATH`, `BLOCKMED_DB_PATH`, `BLOCKMED_INTAKE_DIR`, `BLOCKMED_FEDERATION_DB`, `BLOCKMED_CHECKPOINT_DIR`, `BLOCKMED_CANDIDATES_DIR`).

## Verification
- `.\.venv\Scripts\python.exe -m pytest tests/test_federation_nodes.py -q` covers legacy lifecycle, authenticated `src.server:app` enrollment/heartbeat/approval, enrollment invitation rules, independent node HTTP server, and bidirectional `node_client` health checks.
