"""Merge text and vision drafts."""

from __future__ import annotations

import pytest

from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.merge import merge


def _alteration(gene: str, variant: str, conf: float, *, box: bool = False) -> ProposalDraft:
    span = {"start": 1, "end": 5, "page": 1, "quote_sha256": "a", "verified": True}
    if box:
        span["box"] = (1.0, 2.0, 3.0, 4.0)
    return ProposalDraft(
        event_type="ALTERATION_OBSERVED",
        payload={"gene": gene, "variant": variant},
        field_confidences={"gene": conf, "variant": conf},
        evidence_spans={"gene": span, "variant": span},
        extractor="llm_text",
        generator_version="ingest.llm_text/1",
    )


def test_merge_agreement_raises_confidence():
    text_d = _alteration("EGFR", "L858R", 0.7)
    vision_d = _alteration("EGFR", "L858R", 0.6, box=True)
    merged = merge([text_d], [vision_d])
    assert len(merged) == 1
    assert merged[0].extractor == "merged"
    assert merged[0].field_confidences["gene"] == pytest.approx(0.8)
    assert "box" in merged[0].evidence_spans["gene"]


def _biomarker(name: str, value: float) -> ProposalDraft:
    span = {"start": 1, "end": 5, "page": 1, "quote_sha256": "a", "verified": True}
    return ProposalDraft(
        event_type="BIOMARKER_MEASURED",
        payload={"name": name, "value": value},
        field_confidences={"name": 0.9, "value": 0.9},
        evidence_spans={"name": span, "value": span},
        extractor="llm_text",
        generator_version="ingest.llm_text/1",
    )


def test_merge_conflict_on_value_mismatch():
    a = _biomarker("Hb", 11.2)
    b = _biomarker("Hb", 9.8)
    out = merge([a], [b])
    assert len(out) == 2
    assert out[0].conflict is not None
    assert out[1].conflict is not None
    assert "value" in out[0].conflict["fields"]


def test_merge_passthrough_unmatched():
    lone = _alteration("KRAS", "G12D", 0.5)
    out = merge([lone], [])
    assert len(out) == 1
    assert out[0].extractor == "llm_text"
