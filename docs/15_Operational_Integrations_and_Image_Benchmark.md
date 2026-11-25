# Operational update — 19 November 2026

This update supersedes older statements that authentication and all image
training/blockchain capabilities are absent. It does not establish clinical
validation, hospital affiliation, healthcare compliance, or production readiness.

## Authentication and reference review

The normal application requires a local account. Initial administrator setup
is accepted once, atomically, from the local machine with a trusted origin.
There are no preset credentials. Passwords use salted scrypt hashes; opaque
session cookies are HttpOnly and SameSite Strict, with an eight-hour lifetime.
Session identifiers are hashed in SQLite. Mutations require a session-specific
CSRF token. Invalid login attempts are rate-limited in persistent storage.
Remote authentication requires HTTPS and explicitly trusted origins.

Administrator, reviewer, researcher and viewer roles are enforced on the
server. Account role/status changes revoke its sessions, and the last active
administrator cannot be disabled or demoted. Password rotation verifies the
old password, revokes every previous session and returns a new cookie/CSRF pair.
Concurrent password changes cannot allow an already checked old password to
create a new session after rotation.

Annotation events record the server-authenticated local actor. Researchers
can create/edit drafts; reviewers or administrators can review labels.
Draft/review restrictions run inside the same write transaction as revisions.
Authenticated review means a local account performed the action, not that the
user's clinical credentials or the medical label have been independently verified.

Default storage is `data/auth.sqlite3` and `data/blockmed.sqlite3`; paths are
configurable with `BLOCKMED_AUTH_DB_PATH` and `BLOCKMED_DB_PATH`. The launcher
uses public `/api/health` for readiness and protected `/api/status` for research
telemetry. `.env.example` documents settings; the launcher reads the actual
process environment and does not automatically load that example file.

## Public image benchmark and genuine attribution

The reproducible runner is `python -m experiments.train_public_pneumonia
--output artifacts/pneumonia-public-v2 --epochs 12`. Choose a new output
directory for each run. Downloads come from the official MedMNIST distribution
and source-image mapping; cached data is verified with pinned checksums.

The [MedMNIST maintainers](https://github.com/MedMNIST/MedMNIST) describe
PneumoniaMNIST as a pediatric normal/pneumonia benchmark with 28px inputs,
provided splits and CC BY 4.0 licensing. Its
[published benchmark description](https://www.nature.com/articles/s41597-022-01721-8)
and [dataset site](https://medmnist.com/v2) establish research scope; the
dataset site explicitly excludes clinical use. Attribution accompanies the
generated model bundle.

Local audit found 317 source-case tokens and eight exact image matches shared
between the original training and validation data. The runner removes every
training case token present in validation/test and exact within-split duplicates.
This leaves 3,817 training, 524 validation and 621 test images. It does not
invent patient identities: source-case tokens are unverified grouping proxies.
Thus this modified split is not a directly comparable official leaderboard run.

The first global-pooling baseline achieved only 62.48% test accuracy and
0.85% specificity. The revised spatial CNN retains coarse location information,
uses unweighted log loss, and selects the checkpoint on minimum validation
log loss. A threshold maximizes validation balanced accuracy. The final seed-42
development run observed 85.51% accuracy, 83.52% precision, 95.61% recall,
68.80% specificity, F1 0.89157 and AUROC 0.92262 on 621 test images.
Its selected epoch was 8 and threshold 0.46362. The test split had already been
used in development; these are development results, not a fresh confirmatory
evaluation. No independence-based confidence interval or clinical performance
claim is made. All predictions, split audit and limitations are recorded in
`experiments/reports/pneumonia_public_v2.json`.

The local bundle in `artifacts/pneumonia-public-v2` contains verified tensor-only
weights, architecture/preprocessing identity, provenance and evaluation. It is
not enabled automatically. Use `python start.py --image-model
artifacts/pneumonia-public-v2` or `BLOCKMED_IMAGE_MODEL_DIR` for explicit research
scoring. Only the matching pneumonia task is accepted; breast/TB/melanoma
models remain unavailable unless separately trained and configured.

Grad-CAM now uses the selected class's signed logit gradients with respect to
the actual final convolution activations. The overlay is displayed on the
processed model input. Constant/no-information maps remain unavailable.
This follows the method's [original definition](https://openaccess.thecvf.com/content_iccv_2017/html/Selvaraju_Grad-CAM_Visual_Explanations_ICCV_2017_paper.html);
it is coarse model attribution, not a clinician-reviewed lesion annotation.

## Local blockchain implementation

`blockchain/contracts/ModelRegistry.sol` now enforces owner-assigned validators,
unique votes, existing active rounds, bounded metrics and frozen round committees.
An even-size median averages the middle scores. Open rounds must finish or be
cancelled before committee changes. Penalties require explicit owner action;
asserted validator scores do not independently prove malicious behavior.
Withdrawals use state updates before transfer and a reentrancy guard, consistent
with [Solidity's security guidance](https://docs.soliditylang.org/en/latest/security-considerations.html).

From `blockchain`, use `npm ci --omit=optional`, `npm test`, `npm run local`,
`npm run deploy`, and `npm run anchor -- --state-hash <sha256>` as documented
by the scripts. All RPC targets are restricted to numeric loopback and development
chain IDs. If workspace disk is constrained, dependencies may be installed in
a separate directory and its `node_modules` supplied through
`BLOCKMED_BLOCKCHAIN_NODE_MODULES`.

A real local chain was started on port 18545, the registry deployed, and a
synthetic checkpoint hash submitted and read back independently through the
Python RPC adapter. The candidate remained unvalidated; no metrics or clinical
validity were invented. Evidence is in `experiments/reports/local_blockchain.json`.
`BLOCKMED_BLOCKCHAIN_RPC_URL` and `BLOCKMED_BLOCKCHAIN_MANIFEST` configure the
read-only application adapter. It checks live chain ID, genesis, source hash,
deployed runtime code and deployment receipt before reporting connected.
The app holds no signing key and never automatically sends a transaction.

Ganache uses predictable development accounts and the JS compatibility fallback
on this Node runtime. Its dependency audit reports known development-tool
vulnerabilities; keep it loopback-only, isolated and free of real funds. This
toolchain is not a production blockchain deployment. The temporary QA chain
is stopped after verification; its report records an observed connection.

## Read-only FHIR R4 adapter

Configure `BLOCKMED_FHIR_BASE_URL` and optionally `BLOCKMED_FHIR_BEARER_TOKEN`
outside source control. HTTPS is required for remote endpoints. Numeric
loopback HTTP fixtures require `BLOCKMED_FHIR_ALLOW_LOOPBACK=1`. The adapter
never accepts a target URL from browser input, follows no redirects, bounds
responses to one MiB, has fixed timeouts, and suppresses credential-bearing
errors. Capability status is cached for 30 seconds.

The Integrations tab checks the configured
[FHIR R4 CapabilityStatement](https://hl7.org/fhir/R4/capabilitystatement.html).
Authorized administrators/reviewers can explicitly read one DiagnosticReport
ID. There is no automatic patient search or remote write. A separate offline
export builds a collection Bundle linking a preliminary research Observation
and DiagnosticReport, using [R4 report structure](https://hl7.org/fhir/R4/diagnosticreport.html).
The export is marked research-only and contains an operator-supplied score;
it is not a diagnosis, consent artifact or conformance certification.

Verification used a loopback software fixture with no patient data. A real
hospital endpoint and credentials have not been supplied, so no live hospital
connection is claimed.

## Verification and remaining deployment work

The integrated Python suite passes 149 tests. Four Solidity/EVM tests and 14
frontend Node tests pass. Frontend lint/build pass. Headless Chrome verified
first-admin setup, login/logout, viewer restrictions, server-bound review
identity, persistence/export, expired-session clearing, research image scoring,
gradient attribution, actual local EVM status, FHIR fixture reads/offline export,
password rotation/session revocation, and desktop/mobile layout with no page
errors. Screenshots are in the ignored `artifacts/browser-qa` directory.

Remaining work requires genuine deployment inputs: authorized hospital access,
larger appropriately labelled disease-specific cohorts, external confirmatory
testing, clinical workflow assessment, and a production identity/privacy/
encryption/backup plan. Current accounts authenticate local application users;
they do not provide MFA, institutional federation or professional credential
verification. Annotation files are metadata-only but are not encrypted by the
application. No public chain deployment or real-money operation was performed.
