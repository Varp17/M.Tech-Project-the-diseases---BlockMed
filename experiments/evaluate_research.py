"""Reproducible synthetic benchmark; run from the repository root.

python -m experiments.evaluate_research --rounds 15 --seeds 42 43 44 --output experiments/reports/synthetic_baseline.json
"""
import argparse
import json
from pathlib import Path
import platform
from typing import Any, Dict

import numpy as np
from src.fl_simulation import run_federated_simulation


def build_report(rounds=15, seeds=(42, 43, 44), modes=("fedavg", "fltrust_only", "proposed"),
                 attack="sign_flip", attack_start=6, byzantine_ratio=0.3) -> Dict[str, Any]:
    if not seeds or not modes:
        raise ValueError("At least one seed and defense mode are required")
    runs = [run_federated_simulation(num_rounds=rounds, seed=seed, defense_mode=mode,
                                     attack_type=attack, attack_start_round=attack_start,
                                     byzantine_ratio=byzantine_ratio)
            for mode in modes for seed in seeds]
    summary = {}
    for mode in modes:
        matching = [run for run in runs if run["configuration"]["defense_mode"] == mode]
        summary[mode] = {}
        for metric in ["accuracy", "precision", "recall", "specificity", "f1_score", "auroc",
                       "average_precision", "brier_score", "expected_calibration_error"]:
            values = [run["evaluation_metrics"][-1][metric] for run in matching]
            finite = [value for value in values if value is not None]
            summary[mode][metric] = {
                "mean": float(np.mean(finite)) if finite else None,
                "standard_deviation_across_seeds": float(np.std(finite, ddof=1)) if len(finite) > 1 else None,
                "minimum": min(finite) if finite else None, "maximum": max(finite) if finite else None,
            }
        summary[mode]["rollbacks"] = [sum(run["rollbacks_executed"]) for run in matching]
    return {
        "schema_version": 1, "data_source": "synthetic_gaussian_features", "clinical_use": False,
        "purpose": "Check optimization and defense behavior on a reproducible synthetic task.",
        "limitations": [
            "No real patient data or image model is evaluated; these are not diagnostic performance estimates.",
            "Training, acceptance validation and monitoring examples are disjoint draws of the same artificial task.",
            "The monitoring set is repeatedly observed, not an external blinded test cohort.",
            "Wilson intervals assume independent synthetic examples; real cases require patient-level analysis.",
            "Scores are not calibrated; calibration error is reported without a fitted calibrator.",
            "Sparse-update and noise perturbations are simplified attack heuristics, not published attack reproductions.",
            "No model corruption is injected after aggregation and no oracle identifies clients for punishment.",
        ],
        "runtime": {"python": platform.python_version(), "numpy": np.__version__},
        "seeds": list(seeds), "rounds": rounds, "threshold": 0.5, "summary": summary, "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=15)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--modes", nargs="+", choices=["fedavg", "fltrust_only", "proposed"],
                        default=["fedavg", "fltrust_only", "proposed"])
    parser.add_argument("--attack", choices=["sign_flip", "label_flip", "noise", "neurotoxin"], default="sign_flip")
    parser.add_argument("--attack-start", type=int, default=6)
    parser.add_argument("--byzantine-ratio", type=float, default=0.3)
    parser.add_argument("--output", type=Path, default=Path("experiments/reports/synthetic_baseline.json"))
    args = parser.parse_args()
    report = build_report(args.rounds, args.seeds, args.modes, args.attack, args.attack_start, args.byzantine_ratio)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Synthetic research report: {args.output.resolve()}")
    for mode, metrics in report["summary"].items():
        print(f"{mode}: accuracy={metrics['accuracy']['mean']:.3f}, precision={metrics['precision']['mean']:.3f}, "
              f"recall={metrics['recall']['mean']:.3f}, AUROC={metrics['auroc']['mean']:.3f}")


if __name__ == "__main__":
    main()
