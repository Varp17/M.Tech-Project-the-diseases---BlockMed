# 31. Federation Communication Protocol (Phase 8.1)

## Coordinator Endpoints (`/api/federation`)
| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/status` | Public summary | Coordinator state, thresholds, counts, and node metadata |
| `GET` | `/nodes` | Dashboard RBAC | List registered research nodes |
| `GET` | `/nodes/{node_id}` | Dashboard RBAC | Node details |
| `GET` | `/nodes/{node_id}/health` | Dashboard RBAC | Connection state, heartbeat age, resources, last error |
| `POST` | `/nodes/register` | Machine (one-time) | Register new `node_id` (409 on duplicate); returns one-time `node_token` |
| `POST` | `/nodes/{node_id}/heartbeat` | `X-Node-Token` header | Update `last_heartbeat_at`, state, model ID, resources |
| `POST` | `/nodes/{node_id}/approve` | Admin RBAC | Approve `PENDING_APPROVAL` node |
| `POST` | `/nodes/{node_id}/suspend` | Admin RBAC | Suspend node (blocks heartbeats with HTTP 403) |
| `POST` | `/nodes/{node_id}/resume` | Admin RBAC | Resume suspended node |
| `GET` | `/events` | Dashboard RBAC | Append-only federation audit events |

## Node States
`PENDING_APPROVAL`, `ONLINE`, `IDLE`, `BUSY`, `DEGRADED`, `STALE` (≥30s default), `OFFLINE` (≥60s default), `SUSPENDED`, `ERROR`.

## Security Controls
- Machine tokens are compared with `secrets.compare_digest` against SHA-256 digests (`token_sha256`).
- Raw tokens are never stored in the coordinator database or returned in `/status`, `/nodes`, or `/events`.
- Human dashboard actions (`approve`, `suspend`, `resume`) require `admin` role via existing session/CSRF auth.
- Loopback-only (`127.0.0.1`) by default.
