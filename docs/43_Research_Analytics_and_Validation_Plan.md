# Research analytics and validation plan

## Current reporting

Open **Workspace → Trained Data & Charts**. Saved benchmark evaluations, recorded
training jobs, epoch histories, per-class results, a confusion matrix, public
image splits and the local intake queue are shown separately. Select a job to
inspect its snapshot records and train, validation or test membership.
The public gallery displays original source partitions. Deduplication and
holdout exclusions can change actual training membership.

The live view polls every five seconds while visible. Intake images refresh
every ten seconds. Server CPU is process CPU time divided by elapsed wall time;
100% represents one logical CPU and multi-core work can exceed 100%. GPU
utilization is unavailable. Daily validation values are grouped by UTC job
completion date using each run's best recorded epoch. Missing values remain
unavailable. The latest 200 jobs are included, so older history may be omitted.

## Evidence and interpretation

The saved PneumoniaMNIST result reports 621 test images, 85.51% accuracy,
89.16% F1 and 0.9226 AUROC. Its evaluation describes prior exposure of the
test split, so treat it as development evidence. The saved DermaMNIST result
reports 2,005 test images, 73.02% accuracy and 0.3773 macro F1. These are
different tasks and cannot establish which model is better. Both are research
benchmarks and have no clinical validation.

MedMNIST's standardized low-resolution images support research comparisons.
The source paper explicitly warns against clinical use. CLAIM recommends
clear reporting of data partitions, reference standards, and external testing.

Sources

- Yang et al., MedMNIST v2, Scientific Data (2023), https://doi.org/10.1038/s41597-022-01721-8
- Tejani et al., CLAIM 2024 Update, https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031/

## Next work, in order

1. Run human walkthroughs on desktop and narrow screens. Exercise both datasets,
   all splits, empty queues, date filters, job selection and unavailable-server
   states. Check keyboard navigation and image loading.
2. Preserve immutable run-level provenance with exact sample IDs and revisions,
   data counts, model identity, seed, preprocessing and duration. Add paginated
   server-side queries before increasing the 200-job reporting window.
3. Record timestamped epoch events and measured CPU, memory and GPU metrics
   with sampling intervals. Separate absent measurements from zero. Add live
   throughput and queue wait time only after collection exists.
4. Evaluate on independent, patient-separated external data with qualified
   review and appropriate authorization. Report class support, macro F1,
   sensitivity, specificity, calibration and confidence intervals. Keep
   threshold selection separate from final evaluation.
5. Compare fixed baselines using identical splits and repeated seeds. Record
   runtime, uncertainty and failure cases. Document site-level variation and
   limitations before making claims about generalization.
