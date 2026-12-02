"""Bulk-accept eligibility for structured rows (offline)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from secondlook.api.intake_helpers import bulk_accept_eligible
from secondlook.case.models import ProposedEvent


def _row(**over) -> ProposedEvent:
    fields = {
        "id": uuid.uuid4(),
        "case_id": uuid.uuid4(),
        "document_id": uuid.uuid4(),
        "event_type": "LAB_RESULT",
        "payload": {"analyte": "hemoglobin", "value": 10.9, "flag": "low"},
        "field_confidences": {"analyte": 1.0, "value": 1.0, "flag": 0.6},
        "evidence_spans": {"analyte": {"ref": "row:2", "verified": True}},
        "extractor": "structured",
        "generator_version": "test/1",
        "status": "pending",
        "occurred_on": date(2026, 11, 19),
        "created_at": datetime.now(UTC),
    }
    fields.update(over)
    return ProposedEvent(**fields)


def test_exactly_read_row_is_eligible_and_computed_flag_is_ignored():
    assert bulk_accept_eligible(_row()) is None


def test_fuzzy_mapped_analyte_needs_a_look():
    row = _row(field_confidences={"analyte": 0.7, "value": 1.0})
    assert bulk_accept_eligible(row) == "low_confidence:analyte"


def test_row_without_any_verified_reference_is_refused():
    assert bulk_accept_eligible(_row(evidence_spans={})) == "unverified"


def test_conflict_and_missing_date_are_refused():
    assert bulk_accept_eligible(_row(conflict={"with": ["proposal:x"]})) == "has_conflict"
    assert bulk_accept_eligible(_row(occurred_on=None)) == "no_clinical_date"
