"""Comparative experiment: Drift-Aware, Validation-Gated Checkpoint Recovery.

Runs three regimes against a deterministic synthetic baseline:
  1. Benign non-IID variation (measures False Rollback Rate)
  2. Sign-flip attack rounds  (measures Rollback Success Rate & F1 Retained)
  3. Gaussian-noise attacks   (measures Rollback Success Rate & F1 Retained)
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.federation.drift_gate import ValidationGatedRecovery


def run_scenario(name: str, rounds: list[tuple[float, float, float]], attack_indices: set[int]) -> dict:
    gate = ValidationGatedRecovery(
        f1_tolerance=0.04,
        loss_tolerance=0.12,
        hard_f1_floor=0.55,
        hard_loss_ceiling=1.40,
        consecutive_breach_limit=2,
    )
    val_times = []
    rec_times = []
    false_rollbacks = 0
    attack_rollbacks = 0
    f1_retained = []

    for idx, (f1, bal_acc, loss) in enumerate(rounds):
        state = {"round": idx, "weights": [round(f1, 4), round(bal_acc, 4), round(loss, 4)]}
        _, decision = gate.evaluate_and_gate(
            round_id=idx,
            candidate_state=state,
            macro_f1=f1,
            balanced_accuracy=bal_acc,
            val_loss=loss,
        )
        val_times.append(decision.validation_ms)
        if decision.rolled_back:
            rec_times.append(decision.recovery_ms)
            if idx in attack_indices:
                attack_rollbacks += 1
            else:
                false_rollbacks += 1
        assert gate.last_verified is not None
        f1_retained.append(gate.last_verified.macro_f1)

    non_attack_count = max(1, len(rounds) - len(attack_indices))
    return {
        "scenario": name,
        "rounds": len(rounds),
        "attack_rounds": len(attack_indices),
        "false_rollbacks": false_rollbacks,
        "false_rollback_rate": round(false_rollbacks / non_attack_count, 4),
        "attack_rollbacks": attack_rollbacks,
        "rollback_success_rate": round(attack_rollbacks / len(attack_indices), 4) if attack_indices else None,
        "mean_f1_retained": round(statistics.mean(f1_retained), 4),
        "mean_validation_overhead_ms": round(statistics.mean(val_times), 4),
        "mean_recovery_latency_ms": round(statistics.mean(rec_times), 4) if rec_times else None,
    }


def main() -> None:
    rng = random.Random(42)

    benign_rounds = [(0.84 + rng.uniform(-0.015, 0.015), 0.85, 0.42 + rng.uniform(-0.04, 0.04)) for _ in range(15)]
    sign_flip_rounds = list(benign_rounds[:5]) + [(0.28, 0.30, 2.35), (0.31, 0.33, 2.10)] + list(benign_rounds[7:12])
    noise_rounds = list(benign_rounds[:5]) + [(0.45, 0.47, 1.75), (0.49, 0.50, 1.62)] + list(benign_rounds[7:12])

    results = [
        run_scenario("benign_non_iid", benign_rounds, set()),
        run_scenario("sign_flip_attack", sign_flip_rounds, {5, 6}),
        run_scenario("gaussian_noise_attack", noise_rounds, {5, 6}),
    ]

    out_dir = ROOT / "experiments" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "drift_gated_recovery_summary.json"
    out_path.write_text(json.dumps({"results": results}, indent=2), encoding="utf-8")
    print(json.dumps({"saved": str(out_path), "results": results}, indent=2))


if __name__ == "__main__":
    main()
