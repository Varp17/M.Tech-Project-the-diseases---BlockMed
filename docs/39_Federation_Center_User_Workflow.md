# 39 — Federation Center User Workflow (Phase 8.1.3C.1)

## Overview

The **Federation Center** manages independent local hospital research nodes communicating operational metadata with the BlockMed coordinator.

## Key Operator Workflows

1. **Inspect status:** Open *Federation Center* to view coordinator status, summary counts, the live SVG topology, and individual hospital cards.
   - `Awaiting verification` means no callback check has completed yet (`health_reachable` is `null`).
   - `Reachable` means the latest callback succeeded.
   - `Unreachable` means the latest callback failed.
   - Missing credential status displays `Unknown`; missing device displays `Not reported`.
2. **Add a research hospital (Admin):**
   - Click **+ Add Hospital**.
   - Enter a lowercase node ID (e.g., `site-d`) and invitation expiry (seconds).
   - Click **Create Invitation** (`POST /api/federation/invitations`).
   - The one-time enrollment token is masked by default. Click **Reveal** only when needed. It is never stored in `localStorage`, `sessionStorage`, URLs, or logs, and is cleared when closing the dialog.
   - Provision the hospital using the local DPAPI-protected workflow, then return to approve its registration.
3. **Approve, suspend, resume, rotate, or revoke (Admin):**
   - **Approve** enables authenticated communication for a pending hospital.
   - **Suspend / Resume** temporarily pauses or restores participation without deleting enrollment.
   - **Rotate** requests a credential replacement.
   - **Revoke** permanently invalidates credentials; a new authorized enrollment is required.
4. **Details & Troubleshooting:** Click **Details** on a card or click a node in the topology to view connectivity, callback status, credentials, runtime PID/device, and recommended operator actions.
5. **Activity history:** Filter recent federation events by hospital using the dropdown.

## Current Limitations

- Interactive browser acceptance across viewports is `NOT RUN` in this session.
- Phase 8.1.3C.2 (strict chronological recovery timestamp comparisons, separate degraded/stale/offline measurements, process creation-time verification, 5-trial statistical run, full regression) and Phase 8.2 remain pending.

## Monitoring and approval
The worker indicator shows Awaiting first cycle until the first cycle timestamp arrives. It shows Delayed when the last cycle is more than three configured intervals old at refresh. A recent cycle with a failed hospital callback can still mean the worker is active. Check the site details for the last successful callback and the last attempt separately.

If approval fails, read the error in the enrollment dialog and retry after resolving the cause. Revoked, missing or invalid credentials require recovery. A new authoritative refresh follows successful actions.

Run npm.cmd --prefix frontend run test:components to verify rendered interactions against controlled responses. Live hospital acceptance is tracked separately.
