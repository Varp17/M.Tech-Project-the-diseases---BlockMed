# Validation report — 17 November 2026

## Automated verification

| Check | Result |
| --- | --- |
| Full Python suite | 114 passed, 33.34 seconds |
| Frontend Node regression suite | 9 passed |
| Frontend production build | Passed; 279.75 kB JS, 86.14 kB gzip |
| Frontend lint | No warnings or errors |
| Git whitespace validation | Passed |
| Live headless Chrome | Desktop and 390px mobile workflow passed; no page errors |
| Actual Windows venv launcher | Per-launch readiness identity matched despite redirector/child PID difference; owned child process tree stopped |

The browser runner checks synthetic scoring, annotation creation/revision,
refresh persistence, export, historical split restrictions, image abstention,
browser image fingerprints, modal Escape and horizontal overflow. It runs
against a disposable database and creates explicitly labelled QA metadata.
Screenshots are saved locally in `artifacts/browser-qa/`.

Python checks include normal and interrupted checkpoint commits, restart in a
fresh interpreter, corrupt snapshots, failed atomic writes, actual aggregation
outcomes, annotation concurrency/revisions/history/split reservations, chunked
upload limits, daemon restart guards, evaluation edge cases, and optional image
model integrity. Seven image-training tests use generated software fixtures;
their results are not medical performance estimates. Fixture models cannot
activate through the application loader.

## Synthetic optimization result

After separating datasets, the 8-round bootstrap produced 77.25% accuracy and
54.5% recall on the 400-example synthetic monitor set for seed 42. Increasing
the training budget to 40 rounds, selecting weights by minimum committee
validation log loss, produced:

| Metric | Observed value |
| --- | --- |
| Accuracy | 92.25% |
| Precision | 97.74% |
| Recall | 86.5% |
| Specificity | 98.0% |
| F1 | 0.91777 |

Selection used validation data; the monitor did not fit parameters or select
the checkpoint. This is one artificial task/seed and does not measure disease
recognition. Existing saved runs are retained. Full metrics, confidence
intervals, selection metadata and the model hash are in
`experiments/reports/default_synthetic_model.json`.

The separate three-seed attack experiment in
`experiments/reports/synthetic_baseline.json` reports mean synthetic monitoring
accuracy of 63.8% for FedAvg and 84.5% for both FLTrust variants under its own
fixed protocol. No post-aggregation corruption or oracle punishment is injected.
This scenario provides no measured advantage for adding rollback to FLTrust.
Its initialization/protocol differs from the dashboard bootstrap above, so the
two reports are not a direct method comparison.

## Local HTTP timing smoke check

At concurrency eight, the final loopback run observed the following latencies.
Other test/browser processes were active; these are local observations, not
production capacity guarantees. Timings exclude the client's semaphore queue.

| Endpoint / operation | Requests | p50 | p95 |
| --- | --- | --- | --- |
| Status | 40 | 34.27 ms | 66.32 ms |
| Synthetic feature scoring | 40 | 57.53 ms | 82.57 ms |
| 512×512 image inspection with abstention | 10 | 164.44 ms | 176.78 ms |

All requests succeeded. The report is `experiments/reports/api_smoke.json`;
reproduce with `python -m experiments.benchmark_api` against a running local
test server. Real image-model inference was not benchmarked because no clinical
image bundle is configured.

## Remaining practical limits

No real labelled clinical image cohort is present, and no clinically trained
bundle was enabled. The new executable trainer/loader still needs appropriately
labelled, permitted images and independent assessment. Authentication,
application-managed encryption, hospital connectivity and external blockchain
consensus are not implemented. The supported operating mode remains a local,
single-process research platform. See the engineering audit for the research
sources and model acceptance gates.
