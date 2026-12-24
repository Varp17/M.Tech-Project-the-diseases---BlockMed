# 41 — Phase 9.3 Reproducible Research Evaluation

> **Research-only public benchmarks.** Neither model is clinically validated. No external hospital cohorts were evaluated.

## 1. Model & Split Summary

| Model | Dataset | Model ID | Best Epoch | Val n | Test n |
|---|---|---|---:|---:|---:|
| Pneumonia (binary) | `PneumoniaMNIST` (28x28 grayscale) | `blockmed-image-v1-f5b526...` | 8 | 524 | 621 |
| Skin Lesion (7-class) | `DermaMNIST` (28x28 RGB) | `derma-public-v1-f7aa76a79925988f` | 7 | 1002 | 2005 |

## 2. Held-Out Test Metrics Summary

| Model | Accuracy | Balanced Accuracy | Precision | Recall | F1 | AUROC |
|---|---:|---:|---:|---:|---:|---:|
| `pneumonia-public-v2` | 0.8551 | 0.8221 | 0.8352 | 0.9561 | 0.8916 | 0.9226 |
| `derma-public-v1` (macro) | 0.7302 | 0.3724 | 0.4662 | 0.3724 | 0.3773 | N/A |

## 3. Pneumonia Test Confusion Matrix (n = 621)

| | Pred Normal | Pred Pneumonia |
|---|---:|---:|
| **Actual Normal** | 161 | 73 |
| **Actual Pneumonia** | 17 | 370 |

## 4. DermaMNIST Test Per-Class Metrics (n = 2,005)

| Class | Label | Support | Precision | Recall | F1 Score |
|---|---|---:|---:|---:|---:|
| `akiec` | Actinic keratoses (akiec) | 66 | 0.3226 | 0.4545 | 0.3774 |
| `bcc` | Basal cell carcinoma (bcc) | 103 | 0.4404 | 0.4660 | 0.4528 |
| `bkl` | Benign keratosis-like lesions (bkl) | 220 | 0.4892 | 0.4136 | 0.4483 |
| `df` | Dermatofibroma (df) | 23 | 0.0000 | 0.0000 | 0.0000 |
| `mel` | Melanoma (mel) | 223 | 0.5203 | 0.2870 | 0.3699 |
| `nv` | Melanocytic nevi (nv) | 1341 | 0.8243 | 0.9165 | 0.8679 |
| `vasc` | Vascular lesions (vasc) | 29 | 0.6667 | 0.0690 | 0.1250 |

## 5. DermaMNIST 7x7 Test Confusion Matrix

| Actual \ Pred | `akiec` | `bcc` | `bkl` | `df` | `mel` | `nv` | `vasc` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`akiec`** | 30 | 14 | 4 | 0 | 3 | 15 | 0 |
| **`bcc`** | 17 | 48 | 14 | 0 | 1 | 22 | 1 |
| **`bkl`** | 20 | 10 | 91 | 0 | 16 | 83 | 0 |
| **`df`** | 4 | 5 | 2 | 0 | 1 | 11 | 0 |
| **`mel`** | 9 | 4 | 30 | 0 | 64 | 116 | 0 |
| **`nv`** | 13 | 21 | 43 | 0 | 35 | 1229 | 0 |
| **`vasc`** | 0 | 7 | 2 | 0 | 3 | 15 | 2 |

## 6. Weakest Held-Out Classes (`DermaMNIST`)

- **`df`**: F1 = `0.0000` (support = `23`)
- **`vasc`**: F1 = `0.1250` (support = `29`)
- **`mel`**: F1 = `0.3699` (support = `223`)

## 7. Research Limitations
- Low-resolution `28x28` public benchmarks (`PneumoniaMNIST`, `DermaMNIST`).
- Severe class imbalance in `DermaMNIST` (`nv` = 1,341 vs `df` = 23, `vasc` = 29 in test).
- Single training seed; uncalibrated scores; not for clinical diagnosis.
- Source-case IDs in `PneumoniaMNIST` are grouping proxies, not authenticated patient IDs.

## 8. Reproducible Command
```powershell
.\.venv\Scripts\python.exe experiments/generate_phase93_report.py
```
