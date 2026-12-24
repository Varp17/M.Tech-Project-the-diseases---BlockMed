"""Phase 9.3: Generate reproducible M.Tech evaluation tables and charts from saved artifacts."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PNEUM_EVAL = ROOT / "artifacts" / "pneumonia-public-v2" / "evaluation.json"
DERMA_EVAL = ROOT / "artifacts" / "dermamnist-v1" / "evaluation.json"
CHART_DIR = ROOT / "artifacts" / "evaluation_charts"
DOC_OUT = ROOT / "docs" / "41_Phase93_Research_Evaluation.md"


def main() -> int:
    pneum = json.loads(PNEUM_EVAL.read_text(encoding="utf-8"))
    derma = json.loads(DERMA_EVAL.read_text(encoding="utf-8"))
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    DOC_OUT.parent.mkdir(parents=True, exist_ok=True)

    pe = pneum["evaluation"]
    cm_p = pe["confusion_matrix"]
    dt = derma["test"]
    derma_balanced_acc = round(float(dt["macro_recall"]), 4)

    weak_classes = sorted(
        [(k, v["f1_score"], v["support"]) for k, v in dt["per_class"].items()],
        key=lambda x: x[1],
    )

    lines = [
        "# 41 — Phase 9.3 Reproducible Research Evaluation",
        "",
        "> **Research-only public benchmarks.** Neither model is clinically validated. No external hospital cohorts were evaluated.",
        "",
        "## 1. Model & Split Summary",
        "",
        "| Model | Dataset | Model ID | Best Epoch | Val n | Test n |",
        "|---|---|---|---:|---:|---:|",
        f"| Pneumonia (binary) | `PneumoniaMNIST` (28x28 grayscale) | `{pneum['model_id'][:24]}...` | {pneum['selection']['epoch']} | {pneum['validation_evaluation']['sample_count']} | {pe['sample_count']} |",
        f"| Skin Lesion (7-class) | `DermaMNIST` (28x28 RGB) | `{derma['model_id']}` | {derma['best_epoch']} | {derma['validation']['sample_count']} | {dt['sample_count']} |",
        "",
        "## 2. Held-Out Test Metrics Summary",
        "",
        "| Model | Accuracy | Balanced Accuracy | Precision | Recall | F1 | AUROC |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f"| `pneumonia-public-v2` | {pe['accuracy']:.4f} | {pe['balanced_accuracy']:.4f} | {pe['precision']:.4f} | {pe['recall']:.4f} | {pe['f1_score']:.4f} | {pe['auroc']:.4f} |",
        f"| `derma-public-v1` (macro) | {dt['accuracy']:.4f} | {derma_balanced_acc:.4f} | {dt['macro_precision']:.4f} | {dt['macro_recall']:.4f} | {dt['macro_f1']:.4f} | N/A |",
        "",
        "## 3. Pneumonia Test Confusion Matrix (n = 621)",
        "",
        "| | Pred Normal | Pred Pneumonia |",
        "|---|---:|---:|",
        f"| **Actual Normal** | {cm_p['true_negative']} | {cm_p['false_positive']} |",
        f"| **Actual Pneumonia** | {cm_p['false_negative']} | {cm_p['true_positive']} |",
        "",
        "## 4. DermaMNIST Test Per-Class Metrics (n = 2,005)",
        "",
        "| Class | Label | Support | Precision | Recall | F1 Score |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for cls, info in dt["per_class"].items():
        lines.append(
            f"| `{cls}` | {info['label']} | {info['support']} | {info['precision']:.4f} | {info['recall']:.4f} | {info['f1_score']:.4f} |"
        )

    lines.extend([
        "",
        "## 5. DermaMNIST 7x7 Test Confusion Matrix",
        "",
        "| Actual \\ Pred | " + " | ".join(f"`{c}`" for c in dt["class_names"]) + " |",
        "|---|" + "---:|" * len(dt["class_names"]),
    ])
    for name, row in zip(dt["class_names"], dt["confusion_matrix"]):
        lines.append(f"| **`{name}`** | " + " | ".join(str(x) for x in row) + " |")

    lines.extend([
        "",
        "## 6. Weakest Held-Out Classes (`DermaMNIST`)",
        "",
    ])
    for cls, f1, sup in weak_classes[:3]:
        lines.append(f"- **`{cls}`**: F1 = `{f1:.4f}` (support = `{sup}`)")

    lines.extend([
        "",
        "## 7. Research Limitations",
        "- Low-resolution `28x28` public benchmarks (`PneumoniaMNIST`, `DermaMNIST`).",
        "- Severe class imbalance in `DermaMNIST` (`nv` = 1,341 vs `df` = 23, `vasc` = 29 in test).",
        "- Single training seed; uncalibrated scores; not for clinical diagnosis.",
        "- Source-case IDs in `PneumoniaMNIST` are grouping proxies, not authenticated patient IDs.",
        "",
        "## 8. Reproducible Command",
        "```powershell",
        ".\\.venv\\Scripts\\python.exe experiments/generate_phase93_report.py",
        "```",
    ])

    DOC_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {DOC_OUT}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np

        # Chart 1: Pneumonia confusion matrix
        mat = np.array([[cm_p["true_negative"], cm_p["false_positive"]], [cm_p["false_negative"], cm_p["true_positive"]]])
        fig, ax = plt.subplots(figsize=(4.5, 4))
        ax.imshow(mat, cmap="Blues")
        ax.set_xticks([0, 1], ["Normal", "Pneumonia"])
        ax.set_yticks([0, 1], ["Normal", "Pneumonia"])
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Actual")
        ax.set_title("PneumoniaMNIST Test Confusion Matrix (n=621)")
        for i in range(2):
            for j in range(2):
                ax.text(j, i, str(mat[i, j]), ha="center", va="center", color="black", fontsize=12, fontweight="bold")
        fig.tight_layout()
        p1 = CHART_DIR / "pneumonia_confusion_matrix.png"
        fig.savefig(p1, dpi=150)
        plt.close(fig)
        print(f"Wrote {p1}")

        # Chart 2: DermaMNIST per-class F1
        names = list(dt["per_class"].keys())
        f1s = [dt["per_class"][c]["f1_score"] for c in names]
        fig, ax = plt.subplots(figsize=(6.5, 4))
        bars = ax.bar(names, f1s, color="#1a73e8")
        ax.set_ylim(0, 1.0)
        ax.set_ylabel("F1 Score")
        ax.set_xlabel("DermaMNIST Sub-Class")
        ax.set_title("DermaMNIST Test Per-Class F1 (n=2,005, Macro F1=0.3773)")
        for bar, val in zip(bars, f1s):
            ax.text(bar.get_x() + bar.get_width() / 2, val + 0.02, f"{val:.2f}", ha="center", va="bottom", fontsize=9)
        fig.tight_layout()
        p2 = CHART_DIR / "dermamnist_per_class_f1.png"
        fig.savefig(p2, dpi=150)
        plt.close(fig)
        print(f"Wrote {p2}")
    except ImportError:
        print("matplotlib not installed; skipped PNG chart generation.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
