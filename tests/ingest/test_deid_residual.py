"""Residual PHI check must block documents that slip past primary rules."""

from __future__ import annotations

from secondlook.ingest import deid
from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import deidentify


def test_residual_check_blocks_leaked_phone():
    text = "Clinical note only. Callback on 9812345678 for scheduling.\n"
    doc = text_to_raw(text, media_type="text/plain")
    deid._TEST_PATTERN_SKIP.add("PHONE")
    try:
        result = deidentify(doc)
    finally:
        deid._TEST_PATTERN_SKIP.discard("PHONE")
    assert result.blocked
    assert any("residual_phone" in r for r in result.block_reasons)
