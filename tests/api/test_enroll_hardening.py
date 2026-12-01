"""Admin CSV formula safety, double profile submits, and withdrawn participants."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from secondlook.study.enrollment import StudyParticipant
from secondlook.study.invites import create_invites

from .test_enroll_routes import API_KEY, PEPPER, PROFILE, _answers, _make_client


@pytest.fixture
def bundle(monkeypatch):
    return _make_client(monkeypatch, require_enrollment=True)


def _new_code(engine) -> str:
    with Session(engine) as s:
        code = create_invites(s, 1, pepper=PEPPER)[0][1]
        s.commit()
    return code


def _consent(client, code):
    step1 = client.post("/api/study/enroll/code", json={"code": code}).json()
    client.post(
        "/api/study/enroll/consent",
        json={
            "enrollment_token": step1["enrollment_token"],
            "consent_version": step1["consent_version"],
            "consent_sha256": step1["consent_sha256"],
            "signed_name": "Dr Pat Example",
            "answers": _answers(),
        },
    )
    return step1["enrollment_token"]


def _enroll(client, engine, **profile):
    code = _new_code(engine)
    tok = _consent(client, code)
    out = client.post(
        "/api/study/enroll/profile", json={"enrollment_token": tok, **PROFILE, **profile}
    )
    assert out.status_code == 200, out.text
    return code, out.json()["token"]


def test_participant_csv_cells_cannot_run_as_formulas(bundle):
    client, engine = bundle
    _enroll(client, engine, full_name='=HYPERLINK("http://x.test","click")', institution="+1 Inst")

    text = client.get(
        "/api/study/admin/participants.csv", headers={"X-Athena-Api-Key": API_KEY}
    ).text
    row = next(r for r in csv.DictReader(io.StringIO(text)) if r["participant_id"] == "P01")
    assert row["full_name"] == '\'=HYPERLINK("http://x.test","click")'
    assert row["institution"] == "'+1 Inst"
    assert row["email"] == PROFILE["email"]  # ordinary values are left alone


def test_profile_submitted_twice_at_once_is_409_not_500(bundle):
    client, engine = bundle
    code = _new_code(engine)
    tok = _consent(client, code)
    # Simulate the first of two racing submits having already written the row:
    # the invite still looks unused, so only the database constraint can catch it.
    with Session(engine) as s:
        s.add(
            StudyParticipant(
                participant_id="P01",
                reviewer_index=0,
                full_name="First submit",
                email=PROFILE["email"],
                registration_number="REG-1",
                specialty="medical_oncology",
                years_in_oncology=1,
                institution="X",
                has_uptodate=False,
                has_nccn=False,
                ai_familiarity=1,
                case_schedule=[],
                created_at=datetime.now(UTC),
            )
        )
        s.commit()

    resp = client.post("/api/study/enroll/profile", json={"enrollment_token": tok, **PROFILE})
    assert resp.status_code == 409


def test_withdrawn_participant_is_fully_signed_out(bundle):
    client, engine = bundle
    code, token = _enroll(client, engine)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/study/me", headers=auth).status_code == 200

    assert client.post("/api/study/withdraw", headers=auth).status_code == 204

    assert client.get("/api/study/me", headers=auth).status_code == 403
    resume = client.post("/api/study/enroll/resume", json={"code": code, "email": PROFILE["email"]})
    assert resume.status_code == 403
    assert "token" not in resume.json()
