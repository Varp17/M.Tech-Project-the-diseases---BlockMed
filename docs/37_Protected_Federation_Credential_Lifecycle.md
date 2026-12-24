# 37. Local federation credentials

## Deployment boundary

Phase 8.1.3B.3 targets one Windows user running the coordinator and the simulated hospitals on loopback. Windows DPAPI protects records in that user's profile. Other programs running as that user may decrypt them. Separate databases and separate processes do not establish independent administrative boundaries. Only use synthetic or public research data. This design requires replacement before cross-machine deployment.

The storage provider calls Windows CryptProtectData and CryptUnprotectData with UI disabled. No fallback writes readable tokens. Directories inherit their parent permissions. Restrict the research data directory to the operator account and authorized system administrators. A different user profile or unavailable DPAPI can require new enrollment.

## First enrollment and normal startup

1. Start the authenticated coordinator under the intended account. An administrator creates a node-bound invitation through POST /api/federation/invitations using the existing session and CSRF control. The invitation is returned once. Avoid logging response bodies.
2. Start the intended hospital with the private interactive prompt. For site A run the following from the project directory.

```powershell
.\.venv\Scripts\python.exe -m src.federation.node --node-id research-site-a --site-name "Research Site A" --port 8101 --storage-dir data\federation\site_a --provision
```

3. Enter the invitation at the hidden prompt. This stages it through DPAPI. Do not include it in command arguments. The supervisor can also stage a per-site invitation using its Python start_node interface. A rejected or expired invitation requires a fresh authorized invitation.
4. Review the pending registration and approve it separately. New registrations receive distinct random heartbeat and callback credentials in the one-time machine response. Ordinary status and event endpoints omit them.
5. For subsequent starts use the same account, site ID, port and storage directory without --provision. The monitor restores registered callbacks on startup and refreshes them during polling. New enrollment is unnecessary for healthy existing records.

## Storage and migration

The coordinator stores protected blobs in callback_tokens beside the federation database. Hospital credentials reside in each site's database directory. The encrypted payload binds the node ID, purpose and format version. The hospital replaces its heartbeat and callback pair together. A write uses a temporary protected file, flush, readback and atomic replacement. The registry uses token digests and adds callback_hash, pending_hash, credential_version, revoked_at, credential_issue and last_callback_success. No plaintext credential column is added.

For legacy callbacks, the monitor validates the node and registered digest. For legacy node_token.json the hospital submits an authenticated heartbeat before migration. Start the coordinator first. An unavailable coordinator or suspended identity may require a later migration retry. Successful migration removes the original file after readback. Backups and filesystem history may retain copies. Existing shared credentials remain shared until the administrator rotates them. Unrecognized legacy files must be reviewed separately.

## Rotation and revocation

Use authenticated admin POST requests with CSRF protection.

- /api/federation/nodes/{node_id}/credentials/rotate stages a fresh pair for an approved, unsuspended site. An offline site remains ROTATION_PENDING. The next authenticated heartbeat receives a DPAPI-protected offer. The hospital stores the pair before presenting the new credential. The coordinator verifies that credential, saves the new callback, commits the version transition and retires the earlier secrets. The old credential remains valid during staging. Use revocation for immediate exclusion. A new callback check establishes reachability.
- /api/federation/nodes/{node_id}/credentials/revoke invalidates the active and pending credentials and outstanding invitations, removes approval, and excludes the site from polling. The node exits on a revoked heartbeat response. Ordinary resume cannot reinstate a revoked identity. Prior audit events remain available.
- Suspension is temporary. Resume an authorized suspended node using the existing administrative route. Re-enrolling a revoked ID requires a fresh invitation and new approval.

## Recovery

Check health_monitor.credential_issues, credential_recovery_at, credentials_missing and the individual credential_status. A missing or corrupt callback affects its own site. If heartbeat authentication remains intact, rotate the pair. If pending state is unreadable, the user profile is lost, or enrollment was committed before local persistence failed, revoke the old enrollment and provision again. Keep the existing research storage. A storage failure after a database commit may leave a superseded encrypted file for local cleanup. Check the registry before retrying an operation.

## Verification boundary

The credential tests exercise real Windows DPAPI, migration with synthetic legacy records, independent monitor processes and a hospital subprocess restart against a loopback router. The existing runtime script uses FastAPI TestClient, three HTTP listeners and a fresh monitor object. It does not demonstrate an independent four-process application restart. Windows process supervision, full browser acceptance and deployment across institutions remain separate work.
