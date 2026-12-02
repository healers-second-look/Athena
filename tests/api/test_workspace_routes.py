"""Doctor workspace API: case list, pages, ask, trials, access."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from secondlook.api.app import create_app
from secondlook.api.db import get_session
from secondlook.api.deps import get_graph, get_store
from secondlook.api.routes import workspace as workspace_routes
from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import Base as CaseBase
from secondlook.case.models import SourceDocumentPage
from secondlook.case.store import CaseStore
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ToolCall, Usage
from secondlook.query.contracts import TrialMatchResult
from secondlook.query.result import QueryResult
from secondlook.staff.models import StaffBase
from secondlook.staff.sessions import CSRF_HEADER
from secondlook.staff.store import StaffStore

DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5433/athena"


class _FakeGraph:
    def query(self, cypher, params=None):
        result = MagicMock()
        result.result_set = []
        return result


@pytest.fixture
def pg_session():
    pytest.importorskip("sqlalchemy")
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    CaseBase.metadata.create_all(engine)
    StaffBase.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
        session.rollback()
    StaffBase.metadata.drop_all(engine)
    CaseBase.metadata.drop_all(engine)


@pytest.fixture
def pg_workspace(pg_session, monkeypatch):
    monkeypatch.delenv("ATHENA_API_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("ATHENA_API_KEY", "test-integration-key")
    monkeypatch.setenv("ATHENA_COOKIE_INSECURE", "1")
    app = create_app()

    def session_dep():
        yield pg_session
        pg_session.commit()

    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_graph] = lambda: _FakeGraph()
    store = CaseStore(pg_session)
    app.dependency_overrides[get_store] = lambda: store
    return app, store, pg_session


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def _scripted_agent_model():
    final = {
        "claims": [{"text": "Verified fact.", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }

    def tool_call(messages, _params, tools):
        assert tools is not None
        return MagicMock(
            text="",
            tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={"genes": ["EGFR"]}),),
            usage=Usage(),
            cost_usd=0.0,
            parsed_json=None,
        )

    final_resp = MagicMock(
        text=json.dumps(final),
        tool_calls=(),
        usage=Usage(),
        cost_usd=0.01,
        parsed_json=final,
    )
    model = FakeChatModel([tool_call, final_resp])
    model.capabilities = Capabilities(vision=False, tools=True)
    return model


@pytest.mark.integration
def test_case_list_counts_and_seen(pg_workspace):
    app, store, session = pg_workspace
    staff = StaffStore(session)
    doc = staff.create_account(
        email="ws@example.com", display_name="W", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="Alpha", cancer_type="NSCLC", stage="IV")
    staff.grant_case_access(case.id, doc.id, role="owner")
    session.commit()
    client = TestClient(app)
    csrf = _login(client, "ws@example.com", "ValidPassphrase9")
    listed = client.get("/api/cases")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["label"] == "Alpha"

    store.append_event(
        case.id,
        event_type="ALTERATION_OBSERVED",
        payload={"gene": "EGFR", "variant": "L858R"},
        occurred_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    session.commit()
    before_seen = client.get("/api/cases?q=alpha")
    assert before_seen.json()["items"][0]["counts"]["unseen_changes"] >= 1

    client.post(f"/api/cases/{case.id}/seen", headers={CSRF_HEADER: csrf})
    after = client.get("/api/cases?filter=new_changes")
    assert all(item["counts"]["unseen_changes"] == 0 for item in after.json()["items"])


@pytest.mark.integration
def test_case_list_query_count_bounded(pg_workspace):
    app, store, session = pg_workspace
    staff = StaffStore(session)
    doc = staff.create_account(
        email="qc@example.com", display_name="Q", role="doctor", password="ValidPassphrase9"
    )
    for i in range(5):
        c = store.create_case(label=f"C{i}", cancer_type="NSCLC")
        staff.grant_case_access(c.id, doc.id, role="owner")
    session.commit()
    client = TestClient(app)
    _login(client, "qc@example.com", "ValidPassphrase9")
    counter = {"n": 0}

    def _count(conn, cursor, statement, parameters, context, executemany):
        counter["n"] += 1

    event.listen(session.bind, "before_cursor_execute", _count)
    client.get("/api/cases?limit=50")
    event.remove(session.bind, "before_cursor_execute", _count)
    # Aggregates are a constant number of queries; "unseen changes" is computed
    # per case on the returned page with the same logic as the Overview's
    # "What changed" card (so the two numbers always agree), costing a small
    # fixed number of queries per case. Bounded by the page size, not the DB.
    n_cases = 5
    assert counter["n"] <= 6 + 3 * n_cases


@pytest.mark.integration
def test_ask_athena_persists_thread(pg_workspace, monkeypatch):
    from secondlook.agent.contract import Claim
    from secondlook.agent.loop import AgentResult
    from secondlook.llm.types import Usage

    app, store, session = pg_workspace
    staff = StaffStore(session)
    staff.create_account(
        email="ask@example.com", display_name="A", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="Ask", cancer_type="NSCLC")
    staff.grant_case_access(case.id, staff.get_by_email("ask@example.com").id, role="owner")
    session.commit()
    app.dependency_overrides[workspace_routes.get_agent_model] = _scripted_agent_model

    def _fake_run_agent(*_a, **_k):
        return AgentResult(
            answer="- Verified fact. [test:ev-1]",
            claims=(Claim(text="Verified fact.", source_ids=("test:ev-1",)),),
            dropped_claims=(),
            refusal=None,
            sources={"test:ev-1": {"title": "Stub", "summary": "ok"}},
            tool_calls=(),
            steps=1,
            usage=Usage(),
            cost_usd=0.0,
            trace_id="trace-test",
            notes=(),
        )

    monkeypatch.setattr("secondlook.api.routes.workspace.run_agent", _fake_run_agent)
    client = TestClient(app)
    csrf = _login(client, "ask@example.com", "ValidPassphrase9")
    resp = client.post(
        f"/api/cases/{case.id}/ask",
        json={"question": "What targets EGFR?"},
        headers={CSRF_HEADER: csrf},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["thread_id"]
    assert data["turn"]["claims"]
    detail = client.get(f"/api/threads/{data['thread_id']}")
    assert detail.status_code == 200
    assert len(detail.json()["turns"]) == 2


@pytest.mark.integration
def test_ask_503_without_model(pg_workspace):
    app, store, session = pg_workspace
    staff = StaffStore(session)
    staff.create_account(
        email="nm@example.com", display_name="N", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="NoModel", cancer_type="NSCLC")
    staff.grant_case_access(case.id, staff.get_by_email("nm@example.com").id, role="owner")
    session.commit()

    def _no_model():
        raise HTTPException(status_code=503, detail="no agent model configured")

    app.dependency_overrides[workspace_routes.get_agent_model] = _no_model
    client = TestClient(app)
    csrf = _login(client, "nm@example.com", "ValidPassphrase9")
    blocked = client.post(
        f"/api/cases/{case.id}/ask",
        json={"question": "Hello?"},
        headers={CSRF_HEADER: csrf},
    )
    assert blocked.status_code == 503


@pytest.mark.integration
def test_trials_and_access_graph_down_ok(pg_workspace, monkeypatch):
    app, store, session = pg_workspace
    staff = StaffStore(session)
    staff.create_account(
        email="tr@example.com", display_name="T", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="T", cancer_type="NSCLC")
    staff.grant_case_access(case.id, staff.get_by_email("tr@example.com").id, role="owner")
    store.append_event(
        case.id,
        event_type="ALTERATION_OBSERVED",
        payload={"gene": "EGFR", "variant": "L858R"},
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    session.commit()

    def _fake_match(*_a, **_k):
        return QueryResult(
            items=(
                TrialMatchResult(
                    trial_id="NCT00000001",
                    bucket="likely_eligible",
                    matched_criteria=["age"],
                ),
            )
        )

    monkeypatch.setattr("secondlook.api.routes.workspace.match_trials_for_case", _fake_match)
    client = TestClient(app)
    _login(client, "tr@example.com", "ValidPassphrase9")
    trials = client.get(f"/api/cases/{case.id}/trials")
    assert trials.status_code == 200
    assert trials.json()["items"] or trials.json()["empty_reason"] is not None

    monkeypatch.setattr(
        "secondlook.api.routes.workspace.query_access_pathways",
        lambda *a, **k: QueryResult(empty_reason="graph unavailable"),
    )
    pathways = client.get(
        "/api/access-pathways?drug=osimertinib&country=india",
        headers={"X-Athena-Api-Key": "test-integration-key"},
    )
    assert pathways.status_code == 200
    assert pathways.json()["empty_reason"]


@pytest.mark.integration
def test_document_page_headers(pg_workspace):
    app, store, session = pg_workspace
    staff = StaffStore(session)
    staff.create_account(
        email="pg@example.com", display_name="P", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="P", cancer_type="NSCLC")
    staff.grant_case_access(case.id, staff.get_by_email("pg@example.com").id, role="owner")
    intake = IntakeStore(session, store)
    doc = intake.add_source_document(
        case.id,
        kind="pdf",
        content_sha256=uuid.uuid4().hex,
        deid_version="v1",
        redaction_counts={},
        status="processed",
        ocr_pages=[1],
    )
    session.add(
        SourceDocumentPage(
            document_id=doc.id,
            page_number=1,
            media_type="image/webp",
            image=b"RIFF",
            width=10,
            height=10,
            coord_scale=0.75,
            mask_version="ingest.masking/1",
            created_at=datetime.now(UTC),
        )
    )
    session.commit()
    client = TestClient(app)
    _login(client, "pg@example.com", "ValidPassphrase9")
    meta = client.get(f"/api/documents/{doc.id}/pages")
    assert meta.status_code == 200
    assert meta.json()["items"][0]["coord_scale"] == 0.75
    page = client.get(f"/api/documents/{doc.id}/pages/1")
    assert page.status_code == 200
    assert "max-age=3600" in page.headers.get("cache-control", "")
    assert page.headers.get("etag")


@pytest.mark.integration
def test_ask_question_is_deidentified_before_model_and_storage(pg_workspace, monkeypatch):
    from secondlook.agent.loop import AgentResult
    from secondlook.llm.types import Usage

    app, store, session = pg_workspace
    staff = StaffStore(session)
    staff.create_account(
        email="deid@example.com", display_name="D", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="DeidAsk", cancer_type="Breast")
    staff.grant_case_access(case.id, staff.get_by_email("deid@example.com").id, role="owner")
    session.commit()
    app.dependency_overrides[workspace_routes.get_agent_model] = _scripted_agent_model
    seen_questions: list[str] = []

    def _fake_run_agent(question, *_a, **_k):
        seen_questions.append(question)
        return AgentResult(
            answer="",
            claims=(),
            dropped_claims=(),
            refusal="no_verified_evidence",
            sources={},
            tool_calls=(),
            steps=1,
            usage=Usage(),
            cost_usd=0.0,
            trace_id="trace-deid",
            notes=(),
        )

    monkeypatch.setattr("secondlook.api.routes.workspace.run_agent", _fake_run_agent)
    client = TestClient(app)
    csrf = _login(client, "deid@example.com", "ValidPassphrase9")
    question = "Patient Name: Asha Verma, UHID: KMH778812. Is she eligible for T-DXd?"
    resp = client.post(
        f"/api/cases/{case.id}/ask", json={"question": question}, headers={CSRF_HEADER: csrf}
    )
    assert resp.status_code == 200
    assert seen_questions and "Asha" not in seen_questions[0]
    assert "KMH778812" not in seen_questions[0]
    stored = client.get(f"/api/threads/{resp.json()['thread_id']}").json()
    blob = str(stored)
    assert "Asha" not in blob and "KMH778812" not in blob and "T-DXd" in blob


def test_access_pathway_country_names_map_to_iso_codes():
    from secondlook.api.routes.workspace import _country_code

    assert _country_code("india") == "IN"
    assert _country_code(" India ") == "IN"
    assert _country_code("us") == "US"
    assert _country_code("in") == "IN"
    assert _country_code("gb") == "GB"


@pytest.mark.integration
def test_case_list_counts_only_real_conflicts(pg_workspace):
    import uuid as _uuid

    from secondlook.case.intake_store import IntakeStore
    from secondlook.case.models import ProposedEvent

    app, store, session = pg_workspace
    staff = StaffStore(session)
    doc = staff.create_account(
        email="cc@example.com", display_name="C", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="Conflicts", cancer_type="Breast")
    staff.grant_case_access(case.id, doc.id, role="owner")
    intake = IntakeStore(session, store)
    source = intake.add_source_document(
        case.id, kind="text", content_sha256="sha-cc", deid_version="v1", redaction_counts={}
    )

    def _proposal(value: str, conflict: dict | None) -> ProposedEvent:
        return ProposedEvent(
            id=_uuid.uuid4(),
            case_id=case.id,
            document_id=source.id,
            event_type="BIOMARKER_MEASURED",
            payload={"name": "Ki-67", "value": value},
            field_confidences={},
            evidence_spans={},
            extractor="llm_text",
            generator_version="test/1",
            status="pending",
            conflict=conflict,
            created_at=datetime.now(UTC),
        )

    intake.add_proposals([_proposal("25%", None)])
    intake.add_proposals([_proposal("30%", {"with": ["event:x"], "fields": ["value"]})])
    session.commit()
    client = TestClient(app)
    _login(client, "cc@example.com", "ValidPassphrase9")
    counts = client.get("/api/cases").json()["items"][0]["counts"]
    assert counts["pending_proposals"] == 2
    assert counts["conflicts"] == 1
