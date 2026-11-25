"""Unvalidated document hints and unit-aware lab-text extraction for research.

Color statistics cannot identify a disease or reliably establish image modality.
Lab values are extracted without diagnosing disease or applying reference ranges.
"""

import io
import re
import warnings
from typing import Any, Dict

import numpy as np
from PIL import Image


class DocumentClassifierEngine:
    @classmethod
    def classify_image_bytes(cls, image_bytes: bytes, filename: str = "") -> Dict[str, Any]:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as original:
                w, h = original.size
                if w * h > 20_000_000:
                    raise ValueError("Image exceeds the 20 megapixel processing limit")
                original.thumbnail((256, 256))
                arr = np.asarray(original.convert("RGB"), dtype=np.float32) / 255.0

        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        r_mean, g_mean, b_mean = float(r.mean()), float(g.mean()), float(b.mean())
        color_variance = float(np.var([r_mean, g_mean, b_mean]))
        is_grayscale = float(np.mean(np.abs(r - g))) < 0.035 and float(np.mean(np.abs(r - b))) < 0.035
        is_pink_purple = r_mean > 0.45 and b_mean > 0.40 and g_mean < 0.65 and color_variance > 0.003
        if is_grayscale:
            doc_type, modality, label = "TYPE_B_RADIOGRAPHY", "pulmonary", "Grayscale image: confirm modality manually"
        elif is_pink_purple:
            doc_type, modality, label = "TYPE_C_HISTOPATHOLOGY", "oncology", "Pink/purple image: confirm modality manually"
        else:
            doc_type, modality, label = "TYPE_D_DERMAL_WOUND", None, "Color image: modality undetermined"
        return {
            "document_type": doc_type, "modality": modality, "display_label": label,
            "recommended_disease": None, "confidence_percent": None,
            "classification_method": "unvalidated_color_heuristic", "requires_confirmation": True,
            "clinical_validated": False, "image_dimensions": [w, h],
            "limitations": "Color alone cannot establish modality, anatomy, disease, or diagnostic quality.",
            "color_signature": {"r_mean": round(r_mean, 3), "g_mean": round(g_mean, 3),
                                "b_mean": round(b_mean, 3), "color_variance": round(color_variance, 5)},
        }

    @classmethod
    def parse_lab_report_text(cls, text: str) -> Dict[str, Any]:
        # Keep the printed numeric value. Normalize only when a recognized unit
        # is explicitly present; 38, 38k and 38 lakhs are different quantities.
        patterns = {
            "platelet_count": r"(?:platelet(?:s|\s+count)?|plt)\b",
            "crp_serum": r"(?:crp|c-reactive\s+protein)\b",
            "hba1c": r"(?:hba1c|glycated\s+hemoglobin)\b",
            "wbc_count": r"(?:wbc|tlc|total\s+leukocyte\s+count)\b",
            "hemoglobin": r"(?:hemoglobin|haemoglobin|hgb|hb)\b",
        }
        number = r"([<>≤≥]?)\s*([0-9]+(?:,[0-9]{2,3})*(?:\.[0-9]+)?)"
        units = r"(lakhs?(?:\s*/\s*[uµμ]l)?|(?:[x×]\s*)?10\s*\^?\s*[39]\s*/\s*[uµμlL]+|k(?:\s*/\s*[uµμ]l)?|/\s*[uµμ]l|cells\s*/\s*[uµμ]l|mg\s*/\s*(?:dl|l)|g\s*/\s*(?:dl|l)|mmol\s*/\s*mol|%)(?![A-Za-z0-9])"
        results, parse_warnings = {}, []
        for name, pattern in patterns.items():
            matches = list(re.finditer(pattern + r"[\s:=]*" + number, text, re.IGNORECASE))
            if not matches:
                continue
            if len(matches) > 1:
                parse_warnings.append(f"Multiple {name} values found; first occurrence extracted. Verify dates and columns.")
            match = matches[0]
            unit_match = re.match(r"[ \t]*" + units, text[match.end():], re.IGNORECASE)
            comparator, raw = match.group(1), match.group(2)
            printed_unit = unit_match.group(1) if unit_match else ""
            val = float(raw.replace(",", ""))
            if not np.isfinite(val):
                parse_warnings.append(f"{name}: numeric value is outside the supported range; verify the report.")
                continue
            unit = re.sub(r"\s+", "", printed_unit.lower()).replace("µ", "u").replace("μ", "u").replace("×", "x")
            normalized, normalized_unit = None, None
            if name in ("platelet_count", "wbc_count"):
                if unit in ("/ul", "cells/ul"):
                    normalized, normalized_unit = val, "/uL"
                elif unit in ("k", "k/ul", "x10^3/ul", "10^3/ul", "x103/ul", "103/ul", "x10^9/l", "10^9/l", "x109/l", "109/l"):
                    normalized, normalized_unit = val * 1000, "/uL"
                elif unit.startswith("lakh"):
                    normalized, normalized_unit = val * 100000, "/uL"
            elif name == "crp_serum" and unit in ("mg/l", "mg/dl"):
                normalized, normalized_unit = val * (10 if unit == "mg/dl" else 1), "mg/L"
            elif name == "hba1c" and unit == "%":
                normalized, normalized_unit = val, "%"
            elif name == "hemoglobin" and unit in ("g/dl", "g/l"):
                normalized, normalized_unit = val / (10 if unit == "g/l" else 1), "g/dL"
            if normalized is not None and not np.isfinite(normalized):
                normalized, normalized_unit = None, None
            if normalized is None:
                parse_warnings.append(f"{name}: missing or unsupported unit; no conversion or interpretation performed.")
            results[name] = {
                "value": val, "unit": printed_unit.strip() or None, "comparator": comparator or "=",
                "normalized_value": normalized, "normalized_unit": normalized_unit,
                "status": "NOT_INTERPRETED", "source_text": match.group(0) + (unit_match.group(0) if unit_match else ""),
            }
        return {
            "document_type": "TYPE_A_LAB_REPORT", "modality": "laboratory",
            "extracted_biomarkers": results, "critical_flags_detected": None, "inferred_disease": None,
            "clinical_validated": False, "requires_review": True, "warnings": parse_warnings,
            "limitations": "Text extraction only. Verify units, dates, reference ranges, and values against the original report.",
        }
