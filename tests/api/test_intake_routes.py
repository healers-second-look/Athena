"""API tests for intake and review-edit routes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from secondlook.api.app import create_app
from secondlook.api.db import get_session
from secondlook.api.deps import get_graph, get_review_edit_model, get_store
from secondlook.api.principal import get_staff_store
from secondlook.api.routes import intake as intake_routes
from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import Base
from secondlook.case.store import CaseStore
from secondlook.ingest import deid
from secondlook.ingest.pipeline import IngestModels
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import ModelResponse

DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5433/athena"
KNOWN_MARKER = "SECRET_PATIENT_MARKER_XYZZY_99881"
STRUCTURED = Path(__file__).resolve().parents[1] / "ingest" / "fixtures" / "structured"
DEID = Path(__file__).resolve().parents[1] / "ingest" / "fixtures" / "deid"


def _classify_script(doc_type: str):
    def _inner(*_a, **_k):
        return ModelResponse(
            text=json.dumps({"document_type": doc_type}),
            parsed_json={"document_type": doc_type},
            model="mock",
        )

    return _inner


def _extract_her2_low_confidence(*_a, **_k):
    payload = {
        "events": [
            {
                "event_type": "BIOMARKER_MEASURED",
                "occurred_at": "2026-02-01",
                "fields": {
                    "name": {"value": "HER2", "confidence": 0.5, "quote": "HER2", "page": 1},
                    "value": {"value": "2+", "confidence": 0.5, "quote": "2+", "page": 1},
                },
            }
        ]
    }
    return ModelResponse(text=json.dumps(payload), model="mock")


def _fake_models_text(doc_type: str = "clinical_note") -> IngestModels:
    return IngestModels(
        classify=FakeChatModel([_classify_script(doc_type)]),
        text=FakeChatModel([_extract_her2_low_confidence]),
    )


def _minimal_pypdf() -> bytes:
    import io

    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.add_metadata({"/Title": "deidentified report"})
    buf = io.BytesIO()
    writer.write(buf)
    data = buf.getvalue()
    assert PdfWriter  # used at test time
    return data


@pytest.fixture
def pg_session():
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


@pytest.fixture
def intake_client(pg_session, monkeypatch):
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    app = create_app()
    store = CaseStore(pg_session)

    def session_dep():
        yield pg_session
        pg_session.commit()

    from .fakes_staff import FakeStaffStore

    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_graph] = lambda: None
    app.dependency_overrides[get_staff_store] = lambda: FakeStaffStore()
    return TestClient(app), store, pg_session


@pytest.mark.integration
def test_upload_lab_csv_and_known_identifiers_not_stored(intake_client):
    client, store, pg_session = intake_client
    case = store.create_case(label="API", cancer_type="NSCLC")
    data = (STRUCTURED / "lab_indian_hl.csv").read_bytes()
    response = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("lab.csv", data, "text/csv")},
        data={"known_identifiers": KNOWN_MARKER},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "processed"
    assert KNOWN_MARKER not in response.text
    intake = IntakeStore(pg_session, store)
    for doc in intake.list_documents(case.id):
        assert KNOWN_MARKER not in (doc.deid_text or "")
        assert KNOWN_MARKER not in (doc.status_detail or "")


@pytest.mark.integration
def test_unsupported_type_returns_415(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Bin", cancer_type="NSCLC")
    response = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("data.bin", b"\x00\x01\x02\xff", "application/octet-stream")},
    )
    assert response.status_code == 415


@pytest.mark.integration
def test_upload_oversize_returns_413(intake_client, monkeypatch):
    client, store, _ = intake_client
    monkeypatch.setenv("ATHENA_INGEST_MAX_BYTES", "32")
    case = store.create_case(label="Big", cancer_type="NSCLC")
    response = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("big.csv", b"x" * 64, "text/csv")},
    )
    assert response.status_code == 413


@pytest.mark.integration
def test_structured_accept_returns_changes(intake_client, monkeypatch):
    monkeypatch.delenv("ATHENA_PATIENT_PROJECTION", raising=False)
    client, store, _ = intake_client
    case = store.create_case(label="Accept", cancer_type="NSCLC")
    data = (STRUCTURED / "lab_indian_hl.csv").read_bytes()
    upload = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("lab.csv", data, "text/csv")},
    )
    assert upload.status_code == 200
    props = client.get(f"/api/cases/{case.id}/proposals?status=pending")
    pending = [
        p
        for p in props.json()
        if p["extractor"] == "structured" and not p["conflict"] and p.get("occurred_on")
    ]
    assert pending
    pid = pending[0]["id"]
    first = client.post(f"/api/proposals/{pid}/accept", json={})
    assert first.status_code == 200
    assert first.json()["changes"]["changes"]
    again = client.post(f"/api/proposals/{pid}/accept", json={})
    assert again.status_code == 409


@pytest.mark.integration
def test_bulk_accept_skips_ineligible(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Bulk", cancer_type="NSCLC")
    data = (STRUCTURED / "lab_indian_hl.csv").read_bytes()
    client.post(f"/api/cases/{case.id}/documents", files={"file": ("lab.csv", data, "text/csv")})
    pending = client.get(f"/api/cases/{case.id}/proposals?status=pending").json()
    ids = [p["id"] for p in pending]
    resp = client.post(
        f"/api/cases/{case.id}/proposals/accept-bulk",
        json={"proposal_ids": ids},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] or body["skipped"]


@pytest.mark.integration
def test_review_interpret_apply_with_fake_model(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Review", cancer_type="NSCLC")
    data = (STRUCTURED / "lab_indian_hl.csv").read_bytes()
    client.post(f"/api/cases/{case.id}/documents", files={"file": ("lab.csv", data, "text/csv")})
    props = client.get(f"/api/cases/{case.id}/proposals?status=pending").json()
    lab = next(p for p in props if p["event_type"] == "LAB_RESULT")
    pid = lab["id"]
    payload = json.dumps(
        {
            "edits": [{"proposal_id": pid, "field": "value", "new_value": 6.2}],
            "accept": [],
            "reject": [],
            "new": [],
            "unclear": None,
        }
    )

    def _always_review(*_a, **_k):
        return ModelResponse(text=payload, model="mock")

    model = FakeChatModel([_always_review])
    client.app.dependency_overrides[get_review_edit_model] = lambda: model
    try:
        interpret = client.post(
            f"/api/cases/{case.id}/review/interpret",
            json={
                "instruction": "set the lab value to six point two",
                "proposal_ids": [pid],
                "input_mode": "typed",
            },
        )
        assert interpret.status_code == 200
        plan = interpret.json()["plan"]
        apply = client.post(
            f"/api/cases/{case.id}/review/apply",
            json={"plan": plan, "input_mode": "typed"},
        )
        assert apply.status_code == 200
        assert any(r["status"] == "ok" for r in apply.json()["results"])
    finally:
        client.app.dependency_overrides.pop(get_review_edit_model, None)


@pytest.mark.integration
def test_upload_text_pdf_vcf_fhir_with_fake_models(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Uploads", cancer_type="NSCLC")
    client.app.dependency_overrides[intake_routes._ingest_models] = lambda: _fake_models_text(
        "pathology"
    )
    text_body = (DEID / "pathology_00.txt").read_bytes()
    text_upload = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("note.txt", text_body, "text/plain")},
    )
    assert text_upload.status_code == 200
    assert text_upload.json()["status"] == "processed"

    pdf_upload = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("report.pdf", _minimal_pypdf(), "application/pdf")},
    )
    assert pdf_upload.status_code == 200

    vcf_upload = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("sample.vcf", (STRUCTURED / "snpeff_tp53.vcf").read_bytes(), "text/plain")},
    )
    assert vcf_upload.status_code == 200
    assert vcf_upload.json()["proposal_counts"]

    fhir_upload = client.post(
        f"/api/cases/{case.id}/documents",
        files={
            "file": (
                "bundle.json",
                (STRUCTURED / "fhir_bundle.json").read_bytes(),
                "application/json",
            )
        },
    )
    assert fhir_upload.status_code == 200

    docs = client.get(f"/api/cases/{case.id}/documents")
    assert docs.status_code == 200
    assert len(docs.json()) >= 4
    client.app.dependency_overrides.pop(intake_routes._ingest_models, None)


@pytest.mark.integration
def test_upload_blocked_document(intake_client):
    client, store, pg_session = intake_client
    case = store.create_case(label="Blocked", cancer_type="NSCLC")
    client.app.dependency_overrides[intake_routes._ingest_models] = lambda: _fake_models_text(
        "clinical_note"
    )
    body = b"Clinical note only. Callback on 9812345678 for scheduling.\n"
    deid._TEST_PATTERN_SKIP.add("PHONE")
    try:
        response = client.post(
            f"/api/cases/{case.id}/documents",
            files={"file": ("note.txt", body, "text/plain")},
        )
    finally:
        deid._TEST_PATTERN_SKIP.discard("PHONE")
        client.app.dependency_overrides.pop(intake_routes._ingest_models, None)
    assert response.status_code == 200
    assert response.json()["status"] == "blocked"
    assert response.json()["proposal_counts"] == {}
    doc_id = response.json()["id"]
    detail = client.get(f"/api/documents/{doc_id}")
    assert detail.status_code == 200
    assert detail.json()["deid_text"] is None
    intake = IntakeStore(pg_session, store)
    import uuid as uuid_mod

    assert not [p for p in intake.list_proposals(case.id) if p.document_id == uuid_mod.UUID(doc_id)]


@pytest.mark.integration
def test_get_routes_shapes_and_filters(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Reads", cancer_type="NSCLC")
    client.app.dependency_overrides[intake_routes._ingest_models] = lambda: _fake_models_text(
        "pathology"
    )
    text_body = (DEID / "pathology_00.txt").read_bytes()
    uploaded = client.post(
        f"/api/cases/{case.id}/documents",
        files={"file": ("note.txt", text_body, "text/plain")},
    )
    assert uploaded.status_code == 200
    doc_id = uploaded.json()["id"]
    client.app.dependency_overrides.pop(intake_routes._ingest_models, None)

    docs = client.get(f"/api/cases/{case.id}/documents")
    assert docs.status_code == 200
    row = next(d for d in docs.json() if d["id"] == doc_id)
    assert "proposal_counts" in row and "page_count" in row

    detail = client.get(f"/api/documents/{doc_id}")
    assert detail.status_code == 200
    dbody = detail.json()
    assert dbody["deid_text"]
    assert "page_offsets" in dbody
    assert "9812345678" not in (dbody["deid_text"] or "")

    pending = client.get(f"/api/cases/{case.id}/proposals?status=pending")
    assert pending.status_code == 200
    items = pending.json()
    assert items
    item = items[0]
    assert "low_confidence_fields" in item
    assert "edits" in item
    assert item["low_confidence_fields"]

    pid = item["id"]
    edit = client.post(
        f"/api/proposals/{pid}/edit",
        json={"fields": {"value": "3+"}, "input_mode": "direct"},
    )
    assert edit.status_code == 200
    edited = client.get(f"/api/cases/{case.id}/proposals?status=edited").json()
    assert edited and edited[0]["edits"]
    assert edited[0]["edits"][0]["input_mode"] == "direct"


@pytest.mark.integration
def test_apply_revalidates_a_tampered_plan(intake_client):
    client, store, _ = intake_client
    case = store.create_case(label="Tamper", cancer_type="Breast")
    data = (STRUCTURED / "lab_indian_hl.csv").read_bytes()
    client.post(f"/api/cases/{case.id}/documents", files={"file": ("lab.csv", data, "text/csv")})
    props = client.get(f"/api/cases/{case.id}/proposals?status=pending").json()
    lab = next(p for p in props if p["event_type"] == "LAB_RESULT")
    payload = json.dumps(
        {
            "edits": [{"proposal_id": lab["id"], "field": "value", "new_value": 6.2}],
            "accept": [],
            "reject": [],
            "new": [],
            "unclear": None,
        }
    )
    model = FakeChatModel([lambda *_a, **_k: ModelResponse(text=payload, model="mock")])
    client.app.dependency_overrides[get_review_edit_model] = lambda: model
    try:
        plan = client.post(
            f"/api/cases/{case.id}/review/interpret",
            json={
                "instruction": "six point two",
                "proposal_ids": [lab["id"]],
                "input_mode": "typed",
            },
        ).json()["plan"]
        # The client swaps in a field the event type does not allow.
        plan["edits"][0]["field"] = "patient_name"
        resp = client.post(
            f"/api/cases/{case.id}/review/apply", json={"plan": plan, "input_mode": "typed"}
        )
        assert resp.status_code == 422
        after = client.get(f"/api/cases/{case.id}/proposals?status=pending").json()
        assert next(p for p in after if p["id"] == lab["id"])["payload"] == lab["payload"]
    finally:
        client.app.dependency_overrides.pop(get_review_edit_model, None)


@pytest.mark.integration
def test_apply_accepts_an_undated_fact_with_the_date_the_doctor_gave(intake_client):
    import uuid
    from datetime import UTC, datetime

    from secondlook.case.models import ProposedEvent

    client, store, session = intake_client
    case = store.create_case(label="Dated accept", cancer_type="Breast")
    intake = IntakeStore(session, store)
    doc = intake.add_source_document(
        case.id, kind="text", content_sha256="sha-dated", deid_version="v1", redaction_counts={}
    )
    proposal = ProposedEvent(
        id=uuid.uuid4(),
        case_id=case.id,
        document_id=doc.id,
        event_type="BIOMARKER_MEASURED",
        payload={"name": "Ki-67", "value": "25%"},
        field_confidences={"value": 1.0},
        evidence_spans={},
        extractor="llm_text",
        generator_version="test/1",
        status="pending",
        created_at=datetime.now(UTC),
    )
    intake.add_proposals([proposal])
    session.commit()
    pid = str(proposal.id)
    payload = json.dumps({"edits": [], "accept": [pid], "reject": [], "new": [], "unclear": None})
    model = FakeChatModel([lambda *_a, **_k: ModelResponse(text=payload, model="mock")])
    client.app.dependency_overrides[get_review_edit_model] = lambda: model
    try:
        plan = client.post(
            f"/api/cases/{case.id}/review/interpret",
            json={"instruction": "accept Ki-67", "proposal_ids": [pid], "input_mode": "typed"},
        ).json()["plan"]
        undated = client.post(
            f"/api/cases/{case.id}/review/apply", json={"plan": plan, "input_mode": "typed"}
        ).json()
        assert undated["results"][0]["status"] == "error"
        future = client.post(
            f"/api/cases/{case.id}/review/apply",
            json={"plan": plan, "accept_dates": {pid: "2999-01-01T00:00:00Z"}},
        )
        assert future.status_code == 422
        dated = client.post(
            f"/api/cases/{case.id}/review/apply",
            json={"plan": plan, "accept_dates": {pid: "2023-03-16T00:00:00Z"}},
        ).json()
        assert dated["results"][0]["status"] == "ok"
    finally:
        client.app.dependency_overrides.pop(get_review_edit_model, None)


def test_whisper_non_speech_markers_are_dropped():
    from secondlook.api.routes.intake import _strip_whisper_markers

    assert _strip_whisper_markers(" [BLANK_AUDIO] ") == ""
    assert _strip_whisper_markers("HER2 is 2+ [NOISE] and ECOG is 1") == "HER2 is 2+ and ECOG is 1"
