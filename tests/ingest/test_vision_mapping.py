"""Unit tests for vision page assignment, offset mapping and line masking."""

from __future__ import annotations

from secondlook.ingest.convert import convert
from secondlook.ingest.convert.types import Word
from secondlook.ingest.deid import deidentify
from secondlook.ingest.vision import _deid_to_orig, _event_page, _line_mate_indices


def _w(text, start, end, y):
    return Word(text=text, start=start, end=end, box=(10.0, y, 60.0, y + 20.0), conf=95.0)


def test_line_mates_are_per_redacted_word():
    words = (
        _w("Name:", 0, 5, 0),
        _w("Asha", 6, 10, 0),
        _w("Middle", 11, 17, 100),
        _w("UHID:", 18, 23, 200),
        _w("AB12345", 24, 31, 200),
    )
    masked = _line_mate_indices(words, {1, 4})
    assert masked == {0, 1, 3, 4}  # both labelled lines, never the middle one


def test_deid_offsets_map_back_past_a_redaction():
    raw = "Patient Name: Asha Verma\nHER2 3+ on IHC\n"
    doc = convert(raw.encode(), filename="r.txt", media_type="text/plain")
    result = deidentify(doc)
    deid = str(result.text)
    pos = deid.index("HER2")
    assert raw[_deid_to_orig(result, pos) :].startswith("HER2")


def test_event_page_prefers_named_page_then_quote():
    batch = [(1, "ER positive 90%", (), None), (2, "HER2 3+ by IHC", (), None)]
    named = {"fields": {"name": {"value": "ER", "quote": "ER positive", "page": 2}}}
    quoted = {"fields": {"name": {"value": "HER2", "quote": "HER2 3+"}}}
    nothing = {"fields": {"name": {"value": "PR", "quote": "absent"}}}
    assert _event_page(named, batch) == 2
    assert _event_page(quoted, batch) == 2
    assert _event_page(nothing, batch) == 1


def test_model_dates_must_be_real_iso_dates():
    from secondlook.ingest._draft_build import _iso_date_or_none

    assert _iso_date_or_none("2026-02-11") == "2026-02-11"
    for bad in ("2026-02-30", "11/02/2026", "Feb 2026", 20260211, None):
        assert _iso_date_or_none(bad) is None
