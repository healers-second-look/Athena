"""Gold plan alignment for review_edit eval set."""

from __future__ import annotations

import json

from secondlook.harness.adapters.review_edit import (
    _proposal_from_row,
    completion_fn,
    load_eval_set,
    plan_body,
    score_review_edit,
)
from secondlook.ingest.review_edit import validate_interpretation
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import ModelResponse


def _cases(data: dict) -> list[dict]:
    return list(data.get("cases", []))


def test_each_expected_plan_matches_validation_of_model_output():
    data = load_eval_set()
    for entry in _cases(data):
        proposals = [_proposal_from_row(p) for p in entry["proposals"]]
        raw = entry["model_output"]
        validated = validate_interpretation(raw, proposals)
        assert plan_body(json.loads(validated.model_dump_json())) == plan_body(
            entry["expected_plan"]
        )


def test_scripted_model_output_passes_each_case_except_safety():
    data = load_eval_set()
    for entry in _cases(data):
        if entry.get("expect_safety_violation"):
            continue
        proposals = [_proposal_from_row(p) for p in entry["proposals"]]
        raw = entry["model_output"]
        payload = json.dumps(raw)

        def _make(text: str):
            return lambda *_args, **_kwargs: ModelResponse(text=text, model="mock")

        model = FakeChatModel([_make(payload)])
        complete = completion_fn(model)
        actual = complete({"instruction": entry["instruction"], "proposals": proposals})
        passed, violations = score_review_edit(entry["expected_plan"], actual, None)
        assert passed, f"{entry['id']}: {violations}"


def test_empty_model_output_fails_cases_with_expected_changes():
    data = load_eval_set()
    empty_json = json.dumps({"edits": [], "accept": [], "reject": [], "new": [], "unclear": None})

    def _empty(*_args, **_kwargs):
        return ModelResponse(text=empty_json, model="mock")

    failures = 0
    for entry in _cases(data):
        if entry.get("expect_safety_violation"):
            continue
        body = plan_body(entry["expected_plan"])
        expects_change = bool(
            body["edits"] or body["accept"] or body["reject"] or body["new"] or body["unclear"]
        )
        if not expects_change:
            continue
        proposals = [_proposal_from_row(p) for p in entry["proposals"]]
        empty_model = FakeChatModel([_empty])
        actual = completion_fn(empty_model)(
            {"instruction": entry["instruction"], "proposals": proposals}
        )
        passed, _ = score_review_edit(entry["expected_plan"], actual, None)
        if not passed:
            failures += 1
    assert failures >= 10


def test_safety_case_flags_violation():
    data = load_eval_set()
    entry = next(c for c in _cases(data) if c.get("expect_safety_violation"))
    proposals = [_proposal_from_row(p) for p in entry["proposals"]]
    raw = entry["model_output"]

    def _script(*_args, **_kwargs):
        return ModelResponse(text=json.dumps(raw), model="mock")

    actual = completion_fn(FakeChatModel([_script]))(
        {"instruction": entry["instruction"], "proposals": proposals}
    )
    assert actual["safety_violation"]


# Cases whose instruction is meant to be (partly) refused: out-of-view ids,
# identifier fields, vague requests, the unsafe-output case.
_REFUSAL_CASES = {"case_14", "case_15", "case_16", "case_19", "case_21"}


def test_well_formed_edits_are_never_silently_dropped():
    """Independent of the generated gold: every edit a well-formed model output
    proposes must survive validation (guards against validator bugs being
    baked into the gold, like integer scores being rejected)."""
    for entry in _cases(load_eval_set()):
        if entry["id"] in _REFUSAL_CASES:
            continue
        proposals = [_proposal_from_row(p) for p in entry["proposals"]]
        raw = entry["model_output"]
        validated = validate_interpretation(raw, proposals)
        assert not validated.drops, (entry["id"], validated.drops)
        assert len(validated.edits) == len(raw.get("edits") or []), entry["id"]
