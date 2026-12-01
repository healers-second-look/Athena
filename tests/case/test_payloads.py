"""Offline validation tests for case/payloads.py."""

from __future__ import annotations

import pytest

from secondlook.case.payloads import PayloadError, validate_payload


@pytest.mark.parametrize(
    ("event_type", "payload"),
    [
        ("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1}),
        ("PERFORMANCE_STATUS", {"scale": "KPS", "value": 90, "assessed_on": "2026-01-15"}),
        ("LAB_RESULT", {"analyte": "creatinine", "value": 1.2, "unit": "mg/dL", "flag": "normal"}),
        ("COMORBIDITY", {"condition": "type 2 diabetes", "status": "active"}),
        (
            "DISEASE_ASSESSMENT",
            {
                "status": "stable",
                "modality": "CT",
                "recist": "SD",
                "lesion_sites": ["liver"],
            },
        ),
    ],
)
def test_valid_payloads_normalize(event_type: str, payload: dict):
    out = validate_payload(event_type, payload)
    assert isinstance(out, dict)
    assert out


def test_performance_ecog_out_of_range():
    with pytest.raises(PayloadError, match="ECOG"):
        validate_payload("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 9})


def test_lab_flag_invalid():
    with pytest.raises(PayloadError, match="flag"):
        validate_payload("LAB_RESULT", {"analyte": "WBC", "value": 3, "flag": "weird"})


def test_comorbidity_requires_condition():
    with pytest.raises(PayloadError, match="condition"):
        validate_payload("COMORBIDITY", {"status": "active"})


def test_existing_alteration_still_valid():
    out = validate_payload(
        "ALTERATION_OBSERVED", {"gene": "EGFR", "variant": "T790M", "origin": "somatic"}
    )
    assert out["gene"] == "EGFR"
    assert out["origin"] == "somatic"


def test_biomarker_string_value_still_valid():
    out = validate_payload(
        "BIOMARKER_MEASURED",
        {"name": "HER2", "value": "IHC 2+ / ISH negative"},
    )
    assert out["value"] == "IHC 2+ / ISH negative"


def test_alteration_vaf_is_kept_and_range_checked():
    out = validate_payload(
        "ALTERATION_OBSERVED", {"gene": "PIK3CA", "variant": "p.E542K", "vaf": 0.31}
    )
    assert out["vaf"] == 0.31
    with pytest.raises(PayloadError):
        validate_payload("ALTERATION_OBSERVED", {"gene": "PIK3CA", "variant": "p.E542K", "vaf": 31})
