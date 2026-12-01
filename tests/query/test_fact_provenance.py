from __future__ import annotations

import uuid
from datetime import UTC, datetime

from secondlook.query.case_summary import get_case_summary
from secondlook.query.fact_provenance import fact_provenance_for_event

from .fakes import FakeCase, FakeEvent, FakeStore


def test_provenance_from_document_source():
    event = FakeEvent(
        id=uuid.uuid4(),
        event_type="BIOMARKER_MEASURED",
        payload={"name": "HER2", "value": "3+"},
        occurred_at=datetime(2026, 3, 12, tzinfo=UTC),
        recorded_at=datetime(2026, 3, 12, tzinfo=UTC),
        source_document="document:abc-123",
        recorded_by="staff:111",
    )
    occurred_at, source = fact_provenance_for_event(event)
    assert occurred_at == event.occurred_at
    assert source.kind == "document"
    assert source.document_id == "abc-123"
    assert source.recorded_by_kind == "staff"
    assert source.recorded_by_id == "111"


def test_open_questions_newest_first_and_provenance_on_alteration():
    case_id = uuid.uuid4()
    e1 = uuid.uuid4()
    e2 = uuid.uuid4()
    store = FakeStore(
        case=FakeCase(id=case_id, label="C1", cancer_type="breast cancer"),
        events=[
            FakeEvent(
                id=e1,
                event_type="CLINICAL_QUESTION",
                payload={"text": "Older question"},
                occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
                recorded_at=datetime(2026, 1, 1, tzinfo=UTC),
                recorded_by="staff:9",
            ),
            FakeEvent(
                id=e2,
                event_type="CLINICAL_QUESTION",
                payload={"text": "Newest question"},
                occurred_at=datetime(2026, 2, 1, tzinfo=UTC),
                recorded_at=datetime(2026, 2, 1, tzinfo=UTC),
                recorded_by="staff:9",
            ),
            FakeEvent(
                id=uuid.uuid4(),
                event_type="ALTERATION_OBSERVED",
                payload={"gene": "PIK3CA", "variant": "E542K", "vaf": 0.22},
                occurred_at=datetime(2026, 1, 15, tzinfo=UTC),
                recorded_at=datetime(2026, 1, 15, tzinfo=UTC),
                source_document="document:doc1",
                recorded_by="staff:9",
            ),
        ],
    )
    summary = get_case_summary(store, case_id).items[0]
    assert summary.open_questions == ["Newest question", "Older question"]
    alt = summary.current_state.alterations[0]
    assert alt.vaf == 0.22
    assert alt.source is not None
    assert alt.source.kind == "document"
    assert alt.event_id is not None
