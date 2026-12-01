"""Quote verification and value-in-quote checks."""

from __future__ import annotations

from secondlook.ingest.verify import check_value_in_quote, verify_quote


def test_verify_quote_exact_and_page():
    text = "Page one\nEGFR L858R mutation detected."
    page_offsets = ((1, 0, 9), (2, 9, len(text)))
    match = verify_quote("L858R", text, page_offsets=page_offsets)
    assert match is not None
    assert match.page == 2


def test_verify_quote_whitespace_normalised():
    text = "Value   is  11.2 g/dL"
    match = verify_quote("value is 11.2", text)
    assert match is not None


def test_verify_quote_tolerant_ocr():
    text = "EGFR L858R missense variant"
    match = verify_quote("EGFR L858R missense variatn", text, tolerant=True)
    assert match is not None


def test_numeric_value_in_quote():
    assert check_value_in_quote(11.2, "Result 11.20 g/dL")
    assert check_value_in_quote("11.2", "Result 11.20 g/dL")


def test_gene_alias_value_in_quote():
    assert check_value_in_quote("ERBB2", "HER2 overexpression noted")
