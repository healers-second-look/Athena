"""Regression cases for de-identification: identifiers that must go, and
clinical content that must survive. All values are fictional."""

from __future__ import annotations

from datetime import date

import pytest

from secondlook.ingest.convert import convert
from secondlook.ingest.deid import deidentify


def _deid(text: str, **kwargs):
    doc = convert(text.encode(), filename="r.txt", media_type="text/plain")
    return deidentify(doc, **kwargs)


REPORT = """APOLLO LABS
Patient Name: Sunita Rao    Age/Sex: 54/F    UHID: AP12345
Address: 12 MG Road, Flat 4
Indiranagar, Bangalore 560038
Smt. Kamala Devi accompanied the patient.
Name : MRS. LATA IYER   Ref. By: Dr. R. Menon
DOB: 12/03/1970   Mobile No: 98450 12345
Test Name: Haemoglobin   Result: 11.2 g/dL
pH: 7.35
Drug name: Trastuzumab 6 mg/kg
Dr. to review ER status. Seen by Dr. A. Kumar.
Specimen: Core biopsy left breast. ER positive 90%, HER2 2+.
"""


@pytest.mark.parametrize(
    "identifier",
    [
        "Sunita",
        "Rao",
        "AP12345",
        "12 MG Road",
        "Indiranagar",
        "560038",
        "Kamala",
        "LATA",
        "IYER",
        "Menon",
        "12/03/1970",
        "98450 12345",
        "Kumar",
    ],
)
def test_identifiers_removed(identifier):
    result = _deid(REPORT)
    assert identifier not in result.text
    assert not result.blocked


@pytest.mark.parametrize(
    "clinical",
    [
        "Age/Sex: 54/F",
        "Test Name: Haemoglobin",
        "Result: 11.2 g/dL",
        "pH: 7.35",
        "Drug name: Trastuzumab 6 mg/kg",
        "Dr. to review ER status.",
        "Specimen: Core biopsy left breast.",
        "ER positive 90%, HER2 2+.",
        "APOLLO LABS",
    ],
)
def test_clinical_content_kept(clinical):
    assert clinical in _deid(REPORT).text


def test_age_comes_from_age_sex_field():
    assert _deid(REPORT, reference_date=date(2026, 12, 1)).age_years == 54


def test_dr_match_does_not_cross_lines():
    result = _deid("Seen by Dr. A. Kumar\nSpecimen: Core biopsy\n")
    assert "Specimen: Core biopsy" in result.text


def test_record_ids_removed_without_label_but_public_ids_kept():
    text = "Ref HID. UHD445568 seen.\nTrial NCT01234567, NM_004448.4 and COSM6224 noted.\n"
    out = _deid(text).text
    assert "UHD445568" not in out
    for public in ("NCT01234567", "NM_004448.4", "COSM6224"):
        assert public in out


def test_name_stops_at_next_label_on_single_spaced_ocr_line():
    out = _deid("Patient Name: Kavya Raghunathan Age/Sex: 52/F UHID: KMH4471902\n").text
    assert "Kavya" not in out and "Raghunathan" not in out
    assert "Age/Sex: 52/F" in out
