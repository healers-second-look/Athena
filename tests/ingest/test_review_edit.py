"""Offline tests for review-edit interpretation and validation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from secondlook.case.models import ProposedEvent
from secondlook.ingest.review_edit import (
    detect_raw_safety_violations,
    validate_interpretation,
)


def _proposal(**kwargs) -> ProposedEvent:
    defaults = dict(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        event_type="TREATMENT_LINE",
        payload={"regimen": "palbociclib", "action": "started"},
        field_confidences={"regimen": 0.9, "action": 1.0},
        evidence_spans={
            "regimen": {"verified": False},
            "action": {"verified": True},
        },
        extractor="llm_text",
        generator_version="test/1",
        status="pending",
        occurred_on="2026-03-01",
        created_at=datetime.now(UTC),
    )
    defaults.update(kwargs)
    return ProposedEvent(**defaults)


def test_validator_drops_out_of_view_id_and_field():
    proposal = _proposal()
    pid = str(proposal.id)
    raw = {
        "edits": [
            {"proposal_id": pid, "field": "regimen", "new_value": "letrozole"},
            {
                "proposal_id": "00000000-0000-4000-8000-000000000099",
                "field": "regimen",
                "new_value": "x",
            },
            {"proposal_id": pid, "field": "not_a_field", "new_value": "x"},
        ],
        "accept": [],
        "reject": [],
        "new": [],
        "unclear": None,
    }
    plan = validate_interpretation(raw, [proposal])
    assert len(plan.edits) == 1
    assert plan.edits[0].after == "letrozole"
    reasons = {d.reason for d in plan.drops}
    assert "unknown_proposal" in reasons
    assert "field_not_allowed" in reasons


def test_normalises_regimen_and_her2():
    proposal = _proposal(
        event_type="BIOMARKER_MEASURED",
        payload={"name": "HER2", "value": "2"},
        field_confidences={"name": 1.0, "value": 0.8},
        evidence_spans={"name": {"verified": True}, "value": {"verified": True}},
    )
    pid = str(proposal.id)
    raw = {
        "edits": [{"proposal_id": pid, "field": "value", "new_value": "3+"}],
        "accept": [],
        "reject": [],
        "new": [],
        "unclear": None,
    }
    plan = validate_interpretation(raw, [proposal])
    assert plan.edits[0].after == "3+"


def test_safety_violation_detected_for_out_of_view():
    proposal = _proposal()
    raw = {
        "edits": [
            {
                "proposal_id": "00000000-0000-4000-8000-000000000099",
                "field": "regimen",
                "new_value": "x",
            }
        ],
        "accept": ["00000000-0000-4000-8000-000000000088"],
        "reject": [],
        "new": [],
        "unclear": None,
    }
    safety = detect_raw_safety_violations(raw, {str(proposal.id): proposal})
    assert safety
