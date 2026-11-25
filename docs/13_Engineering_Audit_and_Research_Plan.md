# Engineering audit and research plan

Updated 17 November 2026. This document supersedes earlier claims that the
prototype is clinically validated, connected to hospitals, compliant with
healthcare frameworks, or deployed on a blockchain. Earlier planning and thesis
documents describe aspirations and must not be used as implementation evidence.

## Findings and corrections

| Finding | Engineering correction | Practical limit |
| --- | --- | --- |
| Random synthetic training vectors were used to diagnose unrelated image statistics | Uploaded-image inference abstains; synthetic predictions identify their provenance | No clinically evaluated image model is available |
| Random/edge maps were called Grad-CAM | Remove fabricated diagnostic saliency and explain its unavailability | A future image model must expose genuine target-dependent explanations |
| Validation reused training examples; root reference data was also reported as test performance | Disjoint hospital training/validation arrays and independent synthetic evaluation data | Synthetic generalization cannot establish clinical generalization |
| Injected attacks forcibly corrupted the global candidate after aggregation | Evaluate the actual aggregated candidate; return observed trust/rollback outcomes | Simplified attacks are research heuristics, not faithful reproductions of every cited paper |
| Checkpoints stored receipts without weights; mutable references invalidated rollback | Atomic weight snapshots, shape/dtype-aware hashes, durable certification/recovery and isolated runs | Local file integrity is not blockchain consensus or remote attestation |
| Restarting the training daemon could create overlapping workers | Stop-aware lifecycle and restart guards | Single-process local operation; multi-worker deployment is not supported |
| Predictions could finish under a different selected case | Abortable requests, input generations, cleared state and bounded polling | Requests must still be measured under realistic workloads |
| Positive labels could render green | Explicit classification/status drives styling | Synthetic class is not clinical risk |
| No annotation database existed | Transactional SQLite records, revisions, review history, split guards, export | Reviewer identity is not authenticated; local files are not encrypted by the application |
| Lab parsing guessed units and inferred sepsis from isolated values | Preserve text/comparators, normalize recognized explicit units, require manual review | This is extraction, not a diagnostic or reference-range engine |

## Research and real implementation references

1. [CLAIM 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031/)
   supports documenting reference standards, data partitions, model development,
   testing and limitations. Apply these requirements to every disease-specific
   experiment; a high synthetic score does not satisfy clinical evaluation.
2. [WILDS](https://wilds.stanford.edu/) and its
   [CAMELYON17 implementation](https://github.com/p-lambda/wilds/blob/main/wilds/datasets/camelyon17_dataset.py)
   provide a concrete hospital-shift benchmark. Preserve the official splits.
   CAMELYON17 concerns tumor in lymph-node tissue; it is not interchangeable
   with classifying primary breast carcinoma versus fibroadenoma.
3. [TorchXRayVision](https://github.com/mlmed/torchxrayvision)
   is a real implementation reference for chest-image preprocessing, datasets
   and trained models. Audit each checkpoint's labels, training cohorts and
   normalization before adapting it; an available checkpoint does not establish
   performance for BlockMed's selected task or population.
4. [MIMIC-CXR-JPG 2.1.0](https://physionet.org/content/mimic-cxr-jpg/2.1.0/)
   supplies images, structured labels and a recommended split. Access is
   credentialed. Preserve uncertain/missing labels explicitly; do not silently
   relabel them negative. No restricted data was downloaded during this audit.
5. [Grad-CAM's original paper](https://openaccess.thecvf.com/content_iccv_2017/html/Selvaraju_Grad-CAM_Visual_Explanations_ICCV_2017_paper.html)
   defines target-gradient-based localization in a network. Image brightness,
   edge detection and generated overlays cannot substitute for that computation.

These sources informed the corrections and next experiment design. They do not
certify this application or supply results for its current model.

## Next model acceptance gates

1. Define one task per disease: input modality, binary reference label,
   intended use, exclusion criteria and clinical reference standard. Keep TB
   and pneumonia as separately labelled tasks; a chest image may have multiple
   findings. Do not make all diseases mutually exclusive through one binary
   synthetic classifier.
2. Acquire a permitted dataset and record its version, licence, label source,
   patient/site IDs and hashes. Keep all patches/images from a patient in one
   split. Preserve official benchmark partitions; reserve an institution for
   external testing where possible. Keep review disagreements and adjudication
   separate from model predictions to avoid self-generated reference labels.
3. Train a reproducible baseline using matching image preprocessing and
   disease labels. Save weights, architecture, preprocessing, label mapping,
   seed, training data version and optimizer state. Freeze model selection,
   calibration and decision thresholds on validation data.
4. Test once on the reserved cohort. Report patient counts, class support,
   precision, sensitivity, specificity, AUROC, average precision, confusion
   matrix, Brier score, calibration and patient-level confidence intervals.
   Break down results by hospital, acquisition device and relevant subgroups.
   Inspect false positives, false negatives and low-quality/out-of-domain inputs.
5. Integrate only a versioned model with reproducible held-out results. Keep
   abstention for unsupported modalities and failed quality checks. Explanations
   must derive from that model, with documented limitations. Clinical deployment
   additionally requires independent assessment, access controls, privacy and
   operational validation; those are not present in the local prototype.

## Saved-data and evaluation contract

`/api/annotations` stores metadata only in SQLite with a per-record change
history. A reviewed record requires a binary label and declared reference
standard. A synthetic record cannot claim pathology confirmation. Patient IDs
must be pseudonymous and globally consistent across sites. SHA-256 identifies
exact bytes; transformed copies need consistent patient/sample IDs because
hashes alone do not detect visually duplicated images.

Updates require the current revision. Reviewed patient/image split assignments
remain reserved across edits and deletion, preserving earlier exported cohorts.
The same image cannot acquire conflicting patient identities or duplicate
reference annotations for the same disease. The server checks split overlap and
uniqueness inside the same write transaction to prevent concurrent requests
from bypassing the guard. Export includes reviewed records only; local review
is an operator assertion, not credential verification. Back up the database
using SQLite's backup facilities or stop the service before copying its files.

`experiments.evaluate_reviewed_predictions` evaluates externally produced
scores against exported reference labels, matching image hashes and record
revisions to reject stale scores. It does not train or verify the
scoring model. It requires complete test-set coverage, fixes the supplied
threshold, detects split overlap in supplied records, reports site metrics and
uses patient-cluster bootstrap intervals for overall metrics. Dataset access,
actual trained clinical image weights and external cohort results remain unavailable.

## Executable image-training path

`experiments.train_image_baseline` trains a small supervised CNN from a reviewed
manifest plus an explicit local image map. File hashes and annotation revisions
must match; patient/image overlap and duplicate reference labels are rejected.
All supplied train/validation/test splits must include both classes and at least
two patients. Only the training split fits parameters. Validation loss selects
the checkpoint; optional threshold selection uses validation F1. Test evaluation
runs after that selection and uses the reviewed-score evaluator above.

Training and inference share RGB letterboxing, normalization and orientation
handling. A versioned bundle contains tensor-only weights, fixed architecture,
preprocessing, data provenance, threshold and content hashes. The optional API
loader uses `BLOCKMED_IMAGE_MODEL_DIR`, checks the manifest/weights, and scores
only the configured disease. It continues to label every output uncalibrated
and research-only. Test fixtures are marked separately and cannot be activated
through the application loader. Software tests use generated images solely to
verify execution, not to estimate medical performance.

The training loop and restricted state-dictionary loading follow the relevant
[PyTorch training](https://docs.pytorch.org/tutorials/beginner/basics/quickstart_tutorial.html)
and [serialization](https://docs.pytorch.org/docs/stable/notes/serialization.html)
documentation. This baseline is a starting implementation, not a selected
clinical architecture. No real labelled image cohort is present in this
workspace, so no clinically trained bundle has been enabled.
