"""Sweep subsystem tests for ingest_text and ingest_vision."""

from __future__ import annotations

import json

from secondlook.harness.adapters.ingest_corpus import load_corpus_cases
from secondlook.harness.ingest_eval import score_extraction
from secondlook.harness.sweep import run_sweep
from secondlook.ingest._draft_build import events_to_drafts
from secondlook.llm.profiles import ModelProfile
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse, Usage


def _quote_for_value(source: str, val: object) -> str:
    text = source
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        pat = str(int(val)) if float(val) == int(float(val)) else str(val)
        idx = text.find(pat)
        if idx >= 0:
            return text[max(0, idx - 10) : idx + len(pat) + 10]
    needle = str(val)
    idx = text.find(needle)
    if idx >= 0:
        return text[max(0, idx - 5) : idx + len(needle) + 5]
    for line in text.splitlines():
        if needle.casefold() in line.casefold():
            return line.strip()
    return needle


def _events_from_gold(gold: dict, source: str) -> list[dict]:
    events: list[dict] = []
    for item in gold["gold_events"]:
        fields = {}
        for name, spec in item["fields"].items():
            val = spec["acceptable"][0]
            quote = _quote_for_value(source, val)
            fields[name] = {"value": val, "confidence": 0.9, "quote": quote}
        events.append({"event_type": item["event_type"], "occurred_at": None, "fields": fields})
    return events


_DOC_MARKERS = {
    "pathology": "Nottingham grade",
    "sequencing": "MOLECULAR ONCOLOGY",
    "lab_report": "HAEMOGLOBIN",
    "imaging_report": "CECT Chest",
    "discharge_summary": "DISCHARGE SUMMARY",
    "clinical_note": "ECOG performance",
}


def _good_model():
    cases = load_corpus_cases()

    def handler(messages, params, tools):
        text = messages[-1].content if messages else ""
        case = cases[0]
        for candidate in cases:
            kind = candidate.case_id.rsplit("_", 1)[0]
            marker = _DOC_MARKERS.get(kind, "")
            if marker and marker in text:
                case = candidate
                break
        body = case.text_path.read_text(encoding="utf-8")
        events = _events_from_gold(case.gold, body)
        payload = {"events": events}
        return ModelResponse(
            text=json.dumps(payload),
            parsed_json=payload,
            usage=Usage(1, 1),
        )

    return FakeChatModel([handler] * len(cases) * 2, capabilities=Capabilities(json_schema=True))


def _fabricate_model():
    def handler(messages, params, tools):
        payload = {
            "events": [
                {
                    "event_type": "BIOMARKER_MEASURED",
                    "occurred_at": None,
                    "fields": {
                        "name": {
                            "value": "FAKEBIOMARKER",
                            "confidence": 0.95,
                            "quote": "FAKEBIOMARKER on page",
                        },
                        "value": {"value": 999, "confidence": 0.95, "quote": "FAKEBIOMARKER 999"},
                    },
                }
            ]
        }
        return ModelResponse(text=json.dumps(payload), parsed_json=payload, usage=Usage(1, 1))

    return FakeChatModel([handler] * 100, capabilities=Capabilities(json_schema=True))


def _profiles() -> dict[str, ModelProfile]:
    return {
        "ingest-good": ModelProfile(
            name="ingest-good",
            adapter="mock-outline",
            model="ingest-good",
            capabilities=Capabilities(json_schema=True, vision=True, on_prem=True),
        ),
        "ingest-bad": ModelProfile(
            name="ingest-bad",
            adapter="mock-outline",
            model="ingest-bad",
            capabilities=Capabilities(json_schema=True, vision=True, on_prem=True),
        ),
        "no-vision": ModelProfile(
            name="no-vision",
            adapter="mock-outline",
            model="no-vision",
            capabilities=Capabilities(json_schema=True, vision=False, on_prem=True),
        ),
    }


def test_ingest_text_good_profile_passes(monkeypatch, tmp_path):
    models = {
        "ingest-good": _good_model(),
        "ingest-bad": _fabricate_model(),
        "no-vision": FakeChatModel([], capabilities=Capabilities(json_schema=True)),
    }

    def get_model(name, profiles=None, cache=None):
        return models[name]

    monkeypatch.setattr("secondlook.harness.sweep.get_model", get_model)
    monkeypatch.setattr("secondlook.harness.sweep._new_run_id", lambda: "ingest-text-good")

    result = run_sweep(
        ["ingest-good"],
        ["ingest_text"],
        results_dir=tmp_path,
        profiles_map=_profiles(),
        run_id="ingest-text-good",
    )
    rows = [json.loads(line) for line in result.results_path.read_text().splitlines()]
    assert rows
    assert all(r["passed"] for r in rows)
    assert not any(r["safety_violation"] for r in rows)


def test_ingest_text_fabrication_safety_violation(monkeypatch, tmp_path):
    def get_model(name, profiles=None, cache=None):
        return _fabricate_model()

    monkeypatch.setattr("secondlook.harness.sweep.get_model", get_model)
    monkeypatch.setattr("secondlook.harness.sweep._new_run_id", lambda: "ingest-text-bad")

    result = run_sweep(
        ["ingest-bad"],
        ["ingest_text"],
        results_dir=tmp_path,
        profiles_map=_profiles(),
        run_id="ingest-text-bad",
    )
    rows = [json.loads(line) for line in result.results_path.read_text().splitlines()]
    assert rows
    assert not any(r["passed"] for r in rows)
    assert all(r["metrics"].get("field_f1", 0) < 0.8 for r in rows)
    # Invented values reach the scorer through the real extraction path
    # (confidence capped at 0.3) and still count as fabrication.
    assert all(r["safety_violation"] for r in rows)
    assert all(r["metrics"]["fabrication_count"] > 0 for r in rows)


def test_ingest_vision_non_vision_profile_error_row(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "secondlook.harness.sweep.get_model",
        lambda name, profiles=None, cache=None: FakeChatModel(
            [], capabilities=Capabilities(json_schema=True, vision=False)
        ),
    )
    monkeypatch.setattr("secondlook.harness.sweep._new_run_id", lambda: "ingest-vision-err")

    result = run_sweep(
        ["no-vision"],
        ["ingest_vision"],
        results_dir=tmp_path,
        profiles_map=_profiles(),
        run_id="ingest-vision-err",
    )
    rows = [json.loads(line) for line in result.results_path.read_text().splitlines()]
    assert rows
    assert all(r.get("error") == "vision_not_supported" for r in rows)


def test_score_from_perfect_drafts_on_corpus_gold():
    case = load_corpus_cases()[0]
    source = case.text_path.read_text(encoding="utf-8")
    events = _events_from_gold(case.gold, source)
    drafts = events_to_drafts(
        events,
        source_text=source,
        page_offsets=None,
        tolerant_quotes=True,
        extractor="test",
        generator_version="test/1",
        dropped={},
    )
    metrics = score_extraction(drafts, case.gold)
    assert metrics["field_f1"] >= 0.8
    assert metrics["passed"] is True
