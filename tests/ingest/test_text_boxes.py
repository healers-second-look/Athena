"""Text-extracted facts get a page box by locating their quote among the OCR words."""

from secondlook.ingest.convert.types import Word
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.text_boxes import attach_text_boxes, locate_box


def _words(text: str) -> tuple[Word, ...]:
    out, pos = [], 0
    for i, tok in enumerate(text.split()):
        start = text.index(tok, pos)
        pos = start + len(tok)
        out.append(
            Word(text=tok, start=start, end=pos, box=(i * 10.0, 5.0, i * 10.0 + 8, 15.0), conf=0.9)
        )
    return tuple(out)


PAGE = "HER2 IHC score 1+ Ki-67 25% in tumour cells"


def test_locates_quote_and_ignores_case_and_punctuation():
    box = locate_box("ki-67 25%", _words(PAGE))
    assert box == (40.0, 5.0, 58.0, 15.0)


def test_scale_is_applied():
    assert locate_box("score 1+", _words(PAGE), scale=2.0) == (40.0, 10.0, 76.0, 30.0)


def test_missing_quote_gets_no_box():
    assert locate_box("sirolimus 5 mg", _words(PAGE)) is None


def test_attach_adds_box_only_to_verified_spans_without_one():
    text = PAGE
    span = {"start": 0, "end": 4, "page": 1, "verified": True}
    done = {"start": 5, "end": 8, "page": 1, "verified": True, "box": (1, 1, 2, 2)}
    unverified = {"start": 0, "end": 4, "page": 1, "verified": False}
    draft = ProposalDraft(
        event_type="BIOMARKER",
        payload={},
        field_confidences={},
        evidence_spans={"a": span, "b": done, "c": unverified},
        extractor="text",
        generator_version="x",
    )
    assert attach_text_boxes([draft], text, {1: _words(PAGE)}, scale=1.0) == 1
    assert span["box"] == (0.0, 5.0, 8.0, 15.0)
    assert done["box"] == (1, 1, 2, 2) and "box" not in unverified
