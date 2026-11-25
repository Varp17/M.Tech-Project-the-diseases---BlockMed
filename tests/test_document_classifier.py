import io

from PIL import Image
import pytest

from src.document_classifier import DocumentClassifierEngine as Parser


@pytest.mark.parametrize("text,expected", [
    ("Platelets: 38 /uL", 38), ("Platelets: 38k", 38000),
    ("Platelet count: 1.5 lakhs", 150000), ("Platelets: 150 x10^9/L", 150000),
    ("Platelet Count: 42,000 /uL", 42000), ("WBC: 4.5 x10^3/uL", 4500),
])
def test_explicit_count_units(text, expected):
    result = Parser.parse_lab_report_text(text)
    biomarker = next(iter(result["extracted_biomarkers"].values()))
    assert biomarker["normalized_value"] == expected
    assert result["inferred_disease"] is None
    assert result["clinical_validated"] is False


def test_missing_units_and_comparators_are_preserved():
    result = Parser.parse_lab_report_text("WBC: 4.5\nCRP: <5 mg/dL\nHemoglobin: 120 g/L\nHbA1c: 6.3 %")
    markers = result["extracted_biomarkers"]
    assert markers["wbc_count"]["normalized_value"] is None
    assert markers["crp_serum"]["normalized_value"] == 50
    assert markers["crp_serum"]["comparator"] == "<"
    assert markers["hemoglobin"]["normalized_value"] == 12
    assert markers["hba1c"]["normalized_value"] == 6.3
    assert all(item["status"] == "NOT_INTERPRETED" for item in markers.values())
    assert result["critical_flags_detected"] is None


def test_repeated_values_request_manual_review():
    result = Parser.parse_lab_report_text("CRP: 8 mg/L\nPrevious CRP: 40 mg/L")
    assert any("Multiple crp" in warning for warning in result["warnings"])


def test_unknown_unit_does_not_match_recognized_prefix():
    result = Parser.parse_lab_report_text("WBC: 4.5 kPa")
    assert result["extracted_biomarkers"]["wbc_count"]["normalized_value"] is None


def test_unrepresentable_numeric_text_does_not_produce_nonfinite_json():
    import json
    result = Parser.parse_lab_report_text("CRP: " + "9" * 400 + " mg/L")
    assert result["extracted_biomarkers"] == {}
    assert result["warnings"]
    assert json.dumps(result, allow_nan=False)


def test_grayscale_does_not_select_tb_from_brightness():
    for brightness in (20, 230):
        buf = io.BytesIO()
        Image.new("L", (100, 100), brightness).save(buf, "PNG")
        result = Parser.classify_image_bytes(buf.getvalue())
        assert result["recommended_disease"] is None
        assert result["confidence_percent"] is None
        assert result["requires_confirmation"] is True
