"""Intake store tests — integration when Postgres is available, else SQLite unit."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest

from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import Base, ProposedEvent
from secondlook.case.store import CaseStore

pytestmark = pytest.mark.integration

DATABASE_URL = os.environ.get(
    "ATHENA_DATABASE_URL", "postgresql+psycopg://athena:athena@localhost:5432/athena"
)


@pytest.fixture
def session():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    Base.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
        db_session.rollback()
    Base.metadata.drop_all(engine)


def test_document_idempotent_on_sha256(session):
    store = CaseStore(session)
    intake = IntakeStore(session, store)
    case = store.create_case(label="Intake A", cancer_type="NSCLC")
    first = intake.add_source_document(
        case.id,
        kind="pdf",
        content_sha256="abc123",
        deid_version="v1",
        redaction_counts={"name": 2},
        deid_text="synthetic report text",
    )
    second = intake.add_source_document(
        case.id,
        kind="pdf",
        content_sha256="abc123",
        deid_version="v1",
        redaction_counts={"name": 0},
    )
    assert first.id == second.id


def test_accept_proposal_creates_event_with_document_provenance(session):
    store = CaseStore(session)
    intake = IntakeStore(session, store)
    case = store.create_case(label="Intake B", cancer_type="NSCLC")
    doc = intake.add_source_document(
        case.id,
        kind="text",
        content_sha256="sha-1",
        deid_version="v1",
        redaction_counts={},
    )
    proposal = ProposedEvent(
        id=uuid.uuid4(),
        case_id=case.id,
        document_id=doc.id,
        event_type="PERFORMANCE_STATUS",
        payload={"scale": "ECOG", "value": 1},
        field_confidences={},
        evidence_spans={},
        extractor="structured",
        generator_version="test/1",
        status="pending",
        created_at=datetime.now(UTC),
    )
    intake.add_proposals([proposal])
    event = intake.accept(proposal.id, occurred_at=datetime(2026, 3, 1, tzinfo=UTC))
    assert event.source_document == f"document:{doc.id}"
    assert intake.get_proposal(proposal.id).committed_event_id == event.id
    with pytest.raises(ValueError, match="already accepted"):
        intake.accept(proposal.id, occurred_at=datetime(2026, 3, 2, tzinfo=UTC))


def test_record_edit_and_reject(session):
    store = CaseStore(session)
    intake = IntakeStore(session, store)
    case = store.create_case(label="Intake C", cancer_type="NSCLC")
    doc = intake.add_source_document(
        case.id,
        kind="pdf",
        content_sha256="sha-2",
        deid_version="v1",
        redaction_counts={},
    )
    proposal = ProposedEvent(
        id=uuid.uuid4(),
        case_id=case.id,
        document_id=doc.id,
        event_type="LAB_RESULT",
        payload={"analyte": "hemoglobin", "value": 11.0, "flag": "low"},
        field_confidences={},
        evidence_spans={},
        extractor="llm_text",
        generator_version="test/1",
        status="pending",
        created_at=datetime.now(UTC),
    )
    intake.add_proposals([proposal])
    intake.record_edit(
        proposal.id,
        field="value",
        old_value=11.0,
        new_value=12.5,
        input_mode="typed",
    )
    updated = intake.get_proposal(proposal.id)
    assert updated.status == "edited"
    assert updated.payload["value"] == 12.5
    intake.reject(proposal.id, reviewer_note="out of scope")
    assert intake.get_proposal(proposal.id).status == "rejected"


def test_accept_defaults_to_the_proposals_clinical_date(session):
    store = CaseStore(session)
    intake = IntakeStore(session, store)
    case = store.create_case(label="Intake D", cancer_type="Breast")
    doc = intake.add_source_document(
        case.id, kind="lab_table", content_sha256="sha-d", deid_version="v1", redaction_counts={}
    )

    def proposal(occurred_on):
        return ProposedEvent(
            id=uuid.uuid4(),
            case_id=case.id,
            document_id=doc.id,
            event_type="LAB_RESULT",
            payload={"analyte": "ALT", "value": 54, "unit": "U/L"},
            field_confidences={},
            evidence_spans={},
            extractor="structured",
            generator_version="test/1",
            status="pending",
            occurred_on=occurred_on,
            created_at=datetime.now(UTC),
        )

    dated, undated = proposal("2026-02-11"), proposal(None)
    intake.add_proposals([dated, undated])
    event = intake.accept(dated.id)
    assert event.occurred_at == datetime(2026, 2, 11, tzinfo=UTC)
    with pytest.raises(ValueError, match="no clinical date"):
        intake.accept(undated.id)


def test_conflict_is_mirrored_onto_the_earlier_proposal(session):
    store = CaseStore(session)
    intake = IntakeStore(session, store)
    case = store.create_case(label="Intake mirror", cancer_type="breast cancer")
    doc = intake.add_source_document(
        case.id, kind="text", content_sha256="sha-mirror", deid_version="v1", redaction_counts={}
    )

    def _proposal(value: str, conflict: dict | None = None) -> ProposedEvent:
        return ProposedEvent(
            id=uuid.uuid4(),
            case_id=case.id,
            document_id=doc.id,
            event_type="BIOMARKER_MEASURED",
            payload={"name": "HER2", "value": value},
            field_confidences={"value": 1.0},
            evidence_spans={},
            extractor="structured",
            generator_version="test/1",
            status="pending",
            conflict=conflict,
            created_at=datetime.now(UTC),
        )

    earlier = intake.add_proposals([_proposal("1+")])[0]
    assert earlier.conflict is None
    later = intake.add_proposals(
        [_proposal("2+", {"with": [f"proposal:{earlier.id}"], "fields": ["value"]})]
    )[0]
    session.refresh(earlier)
    assert earlier.conflict == {"with": [f"proposal:{later.id}"], "fields": ["value"]}
