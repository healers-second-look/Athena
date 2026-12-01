"""Staff sessions, CSRF, case access, audit, and route guard tests."""

from __future__ import annotations

import re
import uuid

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from secondlook.api.app import create_app
from secondlook.api.db import get_session
from secondlook.api.deps import get_store
from secondlook.case.store import CaseStore
from secondlook.staff.sessions import CSRF_HEADER, SESSION_COOKIE
from secondlook.staff.store import StaffStore

DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5433/athena"


@pytest.fixture(autouse=True)
def _clear_login_rate_limit():
    from secondlook.api.routes import auth as auth_module

    auth_module._rate_attempts.clear()
    yield
    auth_module._rate_attempts.clear()


@pytest.fixture
def auth_app(pg_session, monkeypatch):
    monkeypatch.delenv("ATHENA_API_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("ATHENA_API_KEY", "test-integration-key")
    monkeypatch.setenv("ATHENA_COOKIE_INSECURE", "1")
    app = create_app()
    store = CaseStore(pg_session)

    def session_dep():
        yield pg_session
        pg_session.commit()

    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_store] = lambda: store
    return app, store, pg_session


@pytest.fixture
def pg_session():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from secondlook.case.models import Base as CaseBase
    from secondlook.staff.models import StaffBase

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    CaseBase.metadata.create_all(engine)
    StaffBase.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
        db_session.rollback()
    StaffBase.metadata.drop_all(engine)
    CaseBase.metadata.drop_all(engine)


def _login(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.integration
def test_login_logout_cookie_and_csrf(auth_app):
    app, _store, session = auth_app
    staff = StaffStore(session)
    staff.create_account(
        email="a@example.com",
        display_name="A",
        role="doctor",
        password="ValidPassphrase9",
    )
    session.commit()
    client = TestClient(app)
    body = _login(client, "a@example.com", "ValidPassphrase9")
    assert "csrf_token" in body
    cookie = client.cookies.get(SESSION_COOKIE)
    assert cookie
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["csrf_token"]
    out = client.post("/api/auth/logout")
    assert out.status_code == 200


@pytest.mark.integration
def test_login_failure_generic_and_rate_limit(auth_app, monkeypatch):
    from secondlook.api.routes import auth as auth_module

    monkeypatch.setattr(auth_module, "_RATE_MAX", 3)
    app, _store, session = auth_app
    staff = StaffStore(session)
    staff.create_account(
        email="b@example.com",
        display_name="B",
        role="doctor",
        password="ValidPassphrase9",
    )
    session.commit()
    client = TestClient(app)
    saw_429 = False
    for _ in range(6):
        response = client.post(
            "/api/auth/login", json={"email": "b@example.com", "password": "wrong"}
        )
        if response.status_code == 429:
            saw_429 = True
            break
    assert saw_429, "expected per-IP rate limit"
    auth_module._rate_attempts.clear()
    bad = client.post("/api/auth/login", json={"email": "b@example.com", "password": "wrong"})
    assert bad.status_code == 401
    assert "b@example.com" not in bad.text


@pytest.mark.integration
def test_csrf_required_for_staff_posts(auth_app):
    app, store, session = auth_app
    staff_store = StaffStore(session)
    doc = staff_store.create_account(
        email="csrf@example.com",
        display_name="C",
        role="doctor",
        password="ValidPassphrase9",
    )
    case = store.create_case(label="L", cancer_type="NSCLC")
    staff_store.grant_case_access(case.id, doc.id, role="owner")
    session.commit()
    client = TestClient(app)
    _login(client, "csrf@example.com", "ValidPassphrase9")
    blocked = client.post(
        f"/api/cases/{case.id}/events",
        json={
            "event_type": "ALTERATION_OBSERVED",
            "payload": {"gene": "EGFR", "variant": "T790M"},
            "occurred_at": "2026-01-01T00:00:00+00:00",
        },
    )
    assert blocked.status_code == 403
    me = client.get("/api/auth/me")
    token = me.json()["csrf_token"]
    ok = client.post(
        f"/api/cases/{case.id}/events",
        json={
            "event_type": "ALTERATION_OBSERVED",
            "payload": {"gene": "EGFR", "variant": "T790M"},
            "occurred_at": "2026-01-01T00:00:00+00:00",
        },
        headers={CSRF_HEADER: token},
    )
    assert ok.status_code == 200


@pytest.mark.integration
def test_api_key_writes_without_csrf(auth_app):
    app, store, session = auth_app
    case = store.create_case(label="S", cancer_type="NSCLC")
    session.commit()
    client = TestClient(app)
    response = client.post(
        f"/api/cases/{case.id}/events",
        headers={"X-Athena-Api-Key": "test-integration-key"},
        json={
            "event_type": "ALTERATION_OBSERVED",
            "payload": {"gene": "KRAS", "variant": "G12C"},
            "occurred_at": "2026-01-01T00:00:00+00:00",
        },
    )
    assert response.status_code == 200


@pytest.mark.integration
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/cases/{case_id}"),
        ("GET", "/api/cases/{case_id}/changes"),
        ("GET", "/api/cases/{case_id}/queue"),
        ("GET", "/api/cases/{case_id}/brief"),
        ("GET", "/api/cases/{case_id}/timeline"),
        ("GET", "/api/cases/{case_id}/documents"),
        ("GET", "/api/cases/{case_id}/proposals"),
    ],
)
def test_doctor_b_gets_404_on_foreign_case(auth_app, method, path):
    app, store, session = auth_app
    staff_store = StaffStore(session)
    a = staff_store.create_account(
        email="doc-a@example.com",
        display_name="A",
        role="doctor",
        password="ValidPassphrase9",
    )
    staff_store.create_account(
        email="doc-b@example.com",
        display_name="B",
        role="doctor",
        password="ValidPassphrase9",
    )
    case = store.create_case(label="Private", cancer_type="NSCLC")
    staff_store.grant_case_access(case.id, a.id, role="owner")
    session.commit()
    client = TestClient(app)
    _login(client, "doc-b@example.com", "ValidPassphrase9")
    url = path.format(case_id=case.id)
    response = client.request(method, url)
    assert response.status_code == 404


@pytest.mark.integration
def test_staff_creator_becomes_owner(auth_app):
    app, store, session = auth_app
    staff_store = StaffStore(session)
    staff_store.create_account(
        email="creator@example.com",
        display_name="Cr",
        role="doctor",
        password="ValidPassphrase9",
    )
    session.commit()
    client = TestClient(app)
    login = _login(client, "creator@example.com", "ValidPassphrase9")
    response = client.post(
        "/api/cases",
        json={"label": "Mine", "cancer_type": "NSCLC"},
        headers={CSRF_HEADER: login["csrf_token"]},
    )
    assert response.status_code == 200
    case_id = uuid.UUID(response.json()["id"])
    assert staff_store.has_case_access(
        staff_store.get_by_email("creator@example.com").id,
        case_id,
        admin=False,
    )


def _dependency_names(dependant, out: set[str]) -> None:
    for dep in dependant.dependencies:
        if dep.call is not None:
            out.add(getattr(dep.call, "__name__", ""))
        _dependency_names(dep, out)


def test_case_scoped_routes_declare_principal_dependency(monkeypatch):
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    app = create_app()
    missing: list[str] = []
    pattern = re.compile(r"/api/(cases/\{case_id\}|documents/|proposals/|findings/)")
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path == "/api/timeline":
            continue
        if not pattern.search(route.path):
            continue
        names: set[str] = set()
        _dependency_names(route.dependant, names)
        if "get_principal" not in names:
            missing.append(f"{route.methods} {route.path}")
    assert not missing, f"routes missing principal dependency: {missing}"


def test_cors_rejects_wildcard_origin(monkeypatch):
    monkeypatch.setenv("ATHENA_CORS_ORIGINS", "http://localhost:8080,*")
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    with pytest.raises(RuntimeError, match="explicit origins"):
        create_app()


@pytest.mark.integration
def test_csrf_token_is_stable_across_me_calls_and_tabs(auth_app):
    """A second tab calling /me must not invalidate the first tab's token."""
    app, store, session = auth_app
    staff_store = StaffStore(session)
    doc = staff_store.create_account(
        email="tabs@example.com", display_name="T", role="doctor", password="ValidPassphrase9"
    )
    case = store.create_case(label="Tabs", cancer_type="Breast")
    staff_store.grant_case_access(case.id, doc.id, role="owner")
    session.commit()
    client = TestClient(app)
    login_token = _login(client, "tabs@example.com", "ValidPassphrase9")["csrf_token"]
    assert client.get("/api/auth/me").json()["csrf_token"] == login_token
    assert client.post("/api/auth/refresh").json()["csrf_token"] == login_token
    ok = client.post(
        f"/api/cases/{case.id}/events",
        json={
            "event_type": "ALTERATION_OBSERVED",
            "payload": {"gene": "EGFR", "variant": "T790M"},
            "occurred_at": "2026-01-01T00:00:00+00:00",
        },
        headers={CSRF_HEADER: login_token},
    )
    assert ok.status_code == 200
