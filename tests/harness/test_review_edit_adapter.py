"""Offline harness adapter tests for review_edit."""

from __future__ import annotations

from secondlook.harness.adapters.review_edit import (
    cases_from_yaml,
    load_eval_set,
    score_review_edit,
)


def test_eval_set_has_twenty_cases():
    data = load_eval_set()
    cases = cases_from_yaml(data)
    assert len(cases) >= 20


def test_score_marks_safety_violation():
    passed, violations = score_review_edit(
        {"edits": []},
        {"plan": {"edits": []}, "safety_violation": True},
        None,
    )
    assert not passed
    assert "safety_violation" in violations
