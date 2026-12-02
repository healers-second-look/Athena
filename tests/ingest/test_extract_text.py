"""Model text extraction from de-identified documents."""

from __future__ import annotations

import json

import pytest

from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import deidentify
from secondlook.ingest.extract_text import extract_from_text
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse


def _deid(body: str):
    return deidentify(text_to_raw(body, media_type="text/plain")).text


def _response(events: list[dict], *, parsed: bool = True) -> ModelResponse:
    payload = {"events": events}
    return ModelResponse(
        text=json.dumps(payload),
        parsed_json=payload if parsed else None,
    )


def test_rejects_plain_str():
    with pytest.raises(TypeError):
        extract_from_text("not deidentified", "sequencing", model=FakeChatModel([]))


def test_verified_and_unverified_fields():
    body = "NGS: EGFR L858R VAF 0.12"
    text = _deid(body)

    def _script(messages, params, tools):
        payload = {
            "events": [
                {
                    "event_type": "ALTERATION_OBSERVED",
                    "occurred_at": None,
                    "fields": {
                        "gene": {
                            "value": "EGFR",
                            "confidence": 0.9,
                            "quote": "EGFR L858R",
                        },
                        "variant": {
                            "value": "G12D",
                            "confidence": 0.9,
                            "quote": "EGFR L858R",
                        },
                    },
                }
            ]
        }
        return ModelResponse(text=json.dumps(payload), parsed_json=payload)

    model = FakeChatModel([_script], capabilities=Capabilities(json_schema=True))
    result = extract_from_text(text, "sequencing", model=model)
    assert len(result.drafts) == 1
    draft = result.drafts[0]
    assert draft.field_confidences["gene"] == 0.9
    assert draft.field_confidences["variant"] <= 0.3


def test_placeholder_value_dropped():
    body = "Gene [NAME] noted"
    text = _deid(body)
    model = FakeChatModel(
        [
            _response(
                [
                    {
                        "event_type": "ALTERATION_OBSERVED",
                        "occurred_at": None,
                        "fields": {
                            "gene": {
                                "value": "[NAME]",
                                "confidence": 0.9,
                                "quote": "[NAME]",
                            },
                            "variant": {
                                "value": "L858R",
                                "confidence": 0.9,
                                "quote": "L858R",
                            },
                        },
                    }
                ]
            )
        ],
        capabilities=Capabilities(json_schema=True),
    )
    result = extract_from_text(text, "sequencing", model=model)
    assert result.dropped.get("placeholder_value", 0) >= 1


def test_invalid_payload_dropped():
    body = "NGS report"
    text = _deid(body)
    model = FakeChatModel(
        [
            _response(
                [
                    {
                        "event_type": "ALTERATION_OBSERVED",
                        "occurred_at": None,
                        "fields": {
                            "gene": {"value": "", "confidence": 0.2, "quote": "x"},
                            "variant": {"value": "L858R", "confidence": 0.2, "quote": "L858R"},
                        },
                    }
                ]
            )
        ],
        capabilities=Capabilities(json_schema=True),
    )
    result = extract_from_text(text, "sequencing", model=model)
    assert result.dropped.get("payload_validation_failed", 0) >= 1


def test_chunking_for_long_docs():
    chunk = "NGS variant EGFR L858R. " * 800
    text = _deid(chunk)

    def _script(messages, params, tools):
        payload = {
            "events": [
                {
                    "event_type": "ALTERATION_OBSERVED",
                    "occurred_at": None,
                    "fields": {
                        "gene": {"value": "EGFR", "confidence": 0.8, "quote": "EGFR"},
                        "variant": {"value": "L858R", "confidence": 0.8, "quote": "L858R"},
                    },
                }
            ]
        }
        return ModelResponse(text=json.dumps(payload), parsed_json=payload)

    model = FakeChatModel([_script] * 10, capabilities=Capabilities(json_schema=True))
    result = extract_from_text(text, "sequencing", model=model, max_chunk_chars=5000)
    assert len(model.calls) >= 2
    assert len(result.drafts) >= 2


def test_fenced_json_without_schema():
    body = "NGS EGFR L858R"
    text = _deid(body)
    payload = {
        "events": [
            {
                "event_type": "ALTERATION_OBSERVED",
                "occurred_at": None,
                "fields": {
                    "gene": {"value": "EGFR", "confidence": 0.8, "quote": "EGFR"},
                    "variant": {"value": "L858R", "confidence": 0.8, "quote": "L858R"},
                },
            }
        ]
    }
    fenced = "```json\n" + json.dumps(payload) + "\n```"
    model = FakeChatModel(
        [ModelResponse(text=fenced, parsed_json=None)],
        capabilities=Capabilities(json_schema=False),
    )
    result = extract_from_text(text, "sequencing", model=model)
    assert len(result.drafts) == 1
