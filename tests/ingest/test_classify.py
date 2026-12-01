"""Document-type classification (keywords + model fallback)."""

from __future__ import annotations

import json

import pytest

from secondlook.ingest.classify import DOCUMENT_TYPES, classify
from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import deidentify
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse


def _deid_text(body: str):
    doc = text_to_raw(body, media_type="text/plain")
    return deidentify(doc).text


_KEYWORD_SAMPLES = {
    "pathology": "Histopathology report. Gross description: tumour. IHC positive.",
    "sequencing": "NGS panel results. EGFR variant VAF 0.12.",
    "clinical_note": "Clinical history and assessment. Chief complaint: cough.",
    "lab_report": "Haemoglobin 11.2 g/dL reference interval 12-15.",
    "imaging_report": "PET-CT impression: SUV max 4.2. RECIST stable disease.",
    "discharge_summary": "Discharge summary. Date of admission: 2024-01-01. Course in hospital.",
}


@pytest.mark.parametrize("doc_type", DOCUMENT_TYPES)
def test_keyword_classify_each_type(doc_type):
    text = _deid_text(_KEYWORD_SAMPLES[doc_type])
    result = classify(text)
    assert result.document_type == doc_type
    assert result.method == "keywords"


def test_model_fallback_when_keywords_inconclusive():
    ambiguous = _deid_text("General hospital correspondence without specific section headers.")
    model = FakeChatModel(
        [
            ModelResponse(
                text=json.dumps({"document_type": "sequencing"}),
                parsed_json={"document_type": "sequencing"},
            )
        ],
        capabilities=Capabilities(json_schema=True),
    )
    result = classify(ambiguous, model=model)
    assert result.method == "model"
    assert result.document_type == "sequencing"


def test_bad_model_answer_falls_back_to_keywords():
    ambiguous = _deid_text("Note")
    model = FakeChatModel(
        [ModelResponse(text="not json at all")],
        capabilities=Capabilities(json_schema=False),
    )
    result = classify(ambiguous, model=model)
    assert result.method == "keywords"
