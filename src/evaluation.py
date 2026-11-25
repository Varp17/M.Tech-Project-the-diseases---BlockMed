"""Binary evaluation with explicit support, calibration error and uncertainty.

These measures describe a specified evaluation set; they do not establish clinical
validity. Wilson intervals assume independent observations. Real image datasets
require patient/site separated splits and patient-level uncertainty estimates.
"""

from statistics import NormalDist
from typing import Any, Dict

import numpy as np


def _wilson(successes: int, total: int, confidence: float = 0.95):
    if not total:
        return None
    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    radius = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [float(max(0, center - radius)), float(min(1, center + radius))]


def binary_classification_metrics(y_true, probabilities, threshold: float = 0.5, bins: int = 10) -> Dict[str, Any]:
    """Return JSON-safe metrics; undefined ranking measures/intervals are null.

    Threshold must be chosen using validation data, never by optimizing this test
    set. AUROC and average precision group tied scores at a common threshold.
    """
    y = np.asarray(y_true).reshape(-1)
    p = np.asarray(probabilities, dtype=float).reshape(-1)
    if not len(y) or y.shape != p.shape:
        raise ValueError("Labels and probabilities must have equal nonzero lengths")
    if not np.all(np.isin(y, [0, 1])) or not np.all(np.isfinite(p)) or np.any((p < 0) | (p > 1)):
        raise ValueError("Expected binary labels and finite probabilities in [0, 1]")
    if not 0 <= threshold <= 1 or bins < 1:
        raise ValueError("Threshold must be in [0, 1] and bins must be positive")
    y = y.astype(int)
    predicted = p >= threshold
    tp = int(np.sum(predicted & (y == 1)))
    tn = int(np.sum(~predicted & (y == 0)))
    fp = int(np.sum(predicted & (y == 0)))
    fn = int(np.sum(~predicted & (y == 1)))
    positives, negatives = tp + fn, tn + fp
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / positives if positives else 0.0
    specificity = tn / negatives if negatives else 0.0

    # Group score ties so ranking metrics are invariant to row ordering.
    order = np.argsort(-p, kind="stable")
    sorted_p, sorted_y = p[order], y[order]
    endpoints = np.r_[np.flatnonzero(np.diff(sorted_p)), len(y) - 1]
    cum_tp = np.cumsum(sorted_y)[endpoints]
    cum_fp = (endpoints + 1) - cum_tp
    auroc, average_precision = None, None
    if positives and negatives:
        tpr = np.r_[0, cum_tp / positives]
        fpr = np.r_[0, cum_fp / negatives]
        auroc = float(np.sum(np.diff(fpr) * (tpr[1:] + tpr[:-1]) / 2))
        recall_points = np.r_[0, cum_tp / positives]
        average_precision = float(np.sum(np.diff(recall_points) * cum_tp / (endpoints + 1)))

    # Expected calibration error for class-1 probability (equal-width bins).
    bin_indices = np.minimum((p * bins).astype(int), bins - 1)
    reliability_bins = []
    ece = 0.0
    for i in range(bins):
        mask = bin_indices == i
        count = int(mask.sum())
        observed, mean_probability = (float(y[mask].mean()), float(p[mask].mean())) if count else (None, None)
        if count:
            ece += count / len(y) * abs(observed - mean_probability)
        reliability_bins.append({"lower": i / bins, "upper": (i + 1) / bins, "count": count,
                                 "mean_probability": mean_probability, "observed_positive_rate": observed})
    clipped = np.clip(p, 1e-12, 1 - 1e-12)
    return {
        "sample_count": len(y), "threshold": float(threshold),
        "accuracy": (tp + tn) / len(y), "precision": float(precision), "recall": float(recall),
        "specificity": float(specificity),
        "balanced_accuracy": float((recall + specificity) / 2) if positives and negatives else None,
        "f1_score": float(2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else 0.0,
        "auroc": auroc, "average_precision": average_precision,
        "brier_score": float(np.mean((p - y) ** 2)),
        "log_loss": float(-np.mean(y * np.log(clipped) + (1 - y) * np.log(1 - clipped))),
        "expected_calibration_error": float(ece), "calibration_bins": reliability_bins,
        "confusion_matrix": {"true_negative": tn, "false_positive": fp, "false_negative": fn, "true_positive": tp},
        "class_support": {"negative": negatives, "positive": positives},
        "undefined_metrics": [name for name, defined in [("precision", tp + fp), ("recall", positives),
                                                          ("specificity", negatives),
                                                          ("f1_score", 2 * tp + fp + fn)] if not defined],
        "confidence_intervals": {"method": "Wilson score, independent observations", "level": 0.95,
                                 "accuracy": _wilson(tp + tn, len(y)), "precision": _wilson(tp, tp + fp),
                                 "recall": _wilson(tp, positives), "specificity": _wilson(tn, negatives)},
    }
