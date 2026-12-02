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


def test_reference_context_uses_short_refs_and_maps_back() -> None:
    import uuid as _uuid

    from secondlook.case.models import ProposedEvent
    from secondlook.ingest.review_edit import build_reference_context, map_refs_to_ids

    ids = [_uuid.uuid4(), _uuid.uuid4()]
    proposals = [
        ProposedEvent(
            id=ids[0],
            case_id=_uuid.uuid4(),
            document_id=_uuid.uuid4(),
            event_type="BIOMARKER_MEASURED",
            payload={"name": "HER2", "value": "1+"},
            field_confidences={},
            evidence_spans={},
            extractor="llm_text",
            generator_version="t",
            status="pending",
        ),
        ProposedEvent(
            id=ids[1],
            case_id=_uuid.uuid4(),
            document_id=_uuid.uuid4(),
            event_type="PERFORMANCE_STATUS",
            payload={"scale": "ECOG", "value": 1},
            field_confidences={},
            evidence_spans={},
            extractor="llm_text",
            generator_version="t",
            status="pending",
        ),
    ]
    text, refs = build_reference_context(proposals)
    assert text.splitlines()[0].startswith(
        "P1 | BIOMARKER_MEASURED | name=HER2; value=1+ | editable:"
    )
    assert str(ids[0]) not in text
    plan = map_refs_to_ids(
        {
            "edits": [{"proposal_id": "P1", "field": "value", "new_value": "2+"}],
            "accept": ["p2"],
            "reject": ["P9"],
            "new": [],
            "unclear": None,
        },
        refs,
    )
    assert plan["edits"][0]["proposal_id"] == str(ids[0])
    assert plan["accept"] == [str(ids[1])]
    assert plan["reject"] == ["P9"]  # unknown refs stay unknown and are dropped by validation


def test_select_relevant_proposals_narrows_to_named_facts() -> None:
    import uuid as _uuid

    from secondlook.case.models import ProposedEvent
    from secondlook.ingest.review_edit import select_relevant_proposals

    def make(event_type: str, payload: dict) -> ProposedEvent:
        return ProposedEvent(
            id=_uuid.uuid4(),
            case_id=_uuid.uuid4(),
            document_id=_uuid.uuid4(),
            event_type=event_type,
            payload=payload,
            field_confidences={},
            evidence_spans={},
            extractor="llm_text",
            generator_version="t",
            status="pending",
        )

    her2 = make("BIOMARKER_MEASURED", {"name": "HER2", "value": "1+"})
    pr = make("BIOMARKER_MEASURED", {"name": "PR", "value": "Positive (40%)"})
    ecog = make("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1})
    ct = make("DISEASE_ASSESSMENT", {"status": "progression", "modality": "CT"})
    bili = make("LAB_RESULT", {"analyte": "Total Bilirubin", "value": 0.9})
    hba1c = make("LAB_RESULT", {"analyte": "HbA1c", "value": 7.4})
    allp = [her2, pr, ecog, ct, bili, hba1c]

    assert select_relevant_proposals(allp, "HER2 is 2+ and ECOG is 1.") == [her2, ecog]
    assert select_relevant_proposals(allp, "accept the CT result") == [ct]
    assert select_relevant_proposals(allp, "reject the HbA1c") == [hba1c]
    # "total" alone must not pull in Total Bilirubin
    assert bili not in select_relevant_proposals(allp, "total nonsense about HER2")
    # nothing named -> everything is shown and the model reports "unclear"
    assert select_relevant_proposals(allp, "hmm") == allp


def test_no_change_edit_is_read_as_a_confirmation() -> None:
    import uuid as _uuid

    from secondlook.case.models import ProposedEvent
    from secondlook.ingest.review_edit import validate_interpretation

    ecog = ProposedEvent(
        id=_uuid.uuid4(),
        case_id=_uuid.uuid4(),
        document_id=_uuid.uuid4(),
        event_type="PERFORMANCE_STATUS",
        payload={"scale": "ECOG", "value": 1},
        field_confidences={},
        evidence_spans={},
        extractor="llm_text",
        generator_version="t",
        status="pending",
    )
    plan = validate_interpretation(
        {
            "edits": [{"proposal_id": str(ecog.id), "field": "value", "new_value": "1"}],
            "accept": [str(ecog.id)],
            "reject": [],
            "new": [],
            "unclear": None,
        },
        [ecog],
    )
    assert plan.edits == []
    assert [a.proposal_id for a in plan.accept] == [str(ecog.id)]  # once, not twice
