# BlockMed

Local federated-learning research platform with a React dashboard, FastAPI APIs,
recoverable model checkpoints, and SQLite annotation review.

The federated classifier uses synthetic 64-dimensional vectors. Its metrics
measure synthetic classification, not clinical diagnostic accuracy. Local
accounts and role enforcement are enabled by default. An optional, evaluated
PneumoniaMNIST image research model is available locally; image scoring stays
disabled until a bundle is explicitly selected. Read-only FHIR and local EVM
adapters are implemented. No real hospital connection, external blockchain,
or clinical certification is claimed.

## Integrated local research launch

On Windows run `START_PLATFORM.bat --research-stack` or
`.\.venv\Scripts\python.exe start.py --research-stack`. Append `--check`
to build and verify the services, then stop. First launch installs the
blockchain packages and deploys a registry if its manifest is absent.
This mode selects the local pneumonia-public-v2 benchmark bundle unless
overridden. It requires that bundle and the image runtime.

The persistent development chain uses 127.0.0.1:18545, blockchain/chain-data
and blockchain/deployments/local-stack.json. Keep the database and manifest
together. Accounts are predictable. Never expose the RPC port or use real funds.
Each accepted synthetic checkpoint is committed locally first. A separate
Node process then submits its hash and four simulated validation scores.
Inspect the expandable event receipt or /api/blockchain/status. Registry
rounds continue across simulation resets. Contract decisions do not govern
local promotion. An Unconfirmed event means the write may be incomplete.
Check the registry for an open candidate before attempting more writes.
Image scoring is separate from synthetic federated training.

## Run

Use the existing virtual environment, or install `requirements.txt` into one.
Install Node.js/npm for the dashboard. On Windows:

```powershell
.\.venv\Scripts\python.exe start.py
```

The launcher installs frontend dependencies with `npm ci` when absent, rebuilds
the dashboard, and opens `http://127.0.0.1:8000`. It binds to loopback by default.
Use `--no-browser`, `--port 8001`, or `--check` as needed. The API reference is
at `/docs`. `START_PLATFORM.bat` and `start.sh` forward launcher arguments.

On first launch, create the local administrator in the browser using your own
username and passphrase (15–128 characters). There is no preset password.
Administrators can create accounts, change roles, deactivate users and export
records. Researchers can run experiments and save draft annotations; reviewers
can review reference labels; viewers have read-only access. Use **Account
security** to rotate a password and revoke previous sessions.

To explore the trained public pediatric research model already generated in
this workspace:

```powershell
.\.venv\Scripts\python.exe start.py --image-model artifacts/pneumonia-public-v2
```

Select **Image inspection → Chest radiograph → Pneumonia**. The model is
uncalibrated, specific to a low-resolution public benchmark, and not suitable
for clinical diagnosis. Unsupported/mismatched tasks still abstain.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend run test
npm --prefix frontend run lint
npm --prefix frontend run build
```

Tests isolate persistence from live data. `BLOCKMED_DB_PATH` overrides the
annotation database path (default `data/blockmed.sqlite3`).
`BLOCKMED_CHECKPOINT_DIR` overrides the durable run directory (default
`checkpoints_live/durable`). Preserve these directories across restarts and
back them up together with experiment manifests. Reset starts a new simulation
run; annotations are independent.
`BLOCKMED_AUTH_DB_PATH` overrides the account/session database. Preserve it
across restarts. `BLOCKMED_AUTH_MODE=disabled` is an explicit development-only
bypass, used by isolated domain tests; dedicated auth tests use required mode.

## Annotate and evaluate

Use the dashboard annotation panel or `/api/annotations`. Records include a
pseudonymous patient/site ID, image hash, disease, split, reference label,
reference standard, review status, and revision. Conflicting revisions and
patient/image overlap between splits return HTTP 409. Do not enter patient
names or personal identifiers. Image pixels are not saved by this API.

`GET /api/annotations/export` exports reviewed metadata. For scores generated
by a separately trained model, use:

```powershell
.\.venv\Scripts\python.exe -m experiments.evaluate_reviewed_predictions --manifest manifest.json --predictions scores.json --disease breast_cancer --output reports/real-evaluation.json
```

The score file has the form
`{"model_id":"immutable-version","items":[{"annotation_id":"record-id","revision":1,"image_sha256":"64-character-hash","probability":0.7}]}`.
Provide all reviewed real-image test records for the selected disease. The
evaluator rejects missing scores, duplicate IDs, synthetic test labels, and
split overlap; it reports discrimination, calibration, confusion counts,
site results, and patient-cluster bootstrap intervals. Fix thresholds using
validation data before inspecting test results.

## Train an image baseline

The supervised CPU training pipeline accepts reviewed real-image annotations
and an explicit file map. It preserves the supplied patient-level splits,
verifies file hashes/revisions, trains only on training images, selects weights
on validation loss and reports held-out test performance. It uses a small CNN
with shared RGB preprocessing; no weights or datasets are downloaded.

```powershell
.\.venv\Scripts\python.exe -m experiments.train_image_baseline --manifest manifest.json --image-map image_map.json --disease breast_cancer --output artifacts/breast-model-v1 --epochs 10
```

`image_map.json` maps every selected reviewed annotation ID to
`{"path":"images/slide.png","revision":1,"image_sha256":"64-character-hash"}`;
paths are relative to the map file. Training, validation and test splits each
require both classes and at least two patients. The output includes tensor-only
weights, a hashed model manifest, predictions and an evaluation report. To load
a trained bundle for research scoring, set `BLOCKMED_IMAGE_MODEL_DIR` to its
directory before launching. Unsupported diseases and invalid bundles abstain.
Synthetic test-fixture bundles cannot be activated by the app. No real-image
training or clinical performance is claimed without actual labelled data.

See [the engineering audit and research plan](docs/13_Engineering_Audit_and_Research_Plan.md)
for findings, sources, and the remaining clinical-model requirements.
Recorded test, browser, optimization and timing evidence is in
[the validation report](docs/14_Validation_Report.md).
The newer authentication, public-image, FHIR and local-chain verification is
documented in [the operational update](docs/15_Operational_Integrations_and_Image_Benchmark.md).

