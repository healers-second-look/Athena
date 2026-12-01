"""Wrong-code lockout: per visitor behind a trusted header, generous when shared."""

from __future__ import annotations

from secondlook.study import enrollment
from secondlook.study.enrollment import (
    LOCKOUT_SECONDS,
    SHARED_MAX_FAILURES,
    VISITOR_MAX_FAILURES,
    reset_rate_limits,
)

from .test_enroll_routes import _make_client

BAD_CODE = {"code": "ATH-0000-00"}


def _wrong(client, ip=None):
    headers = {"X-Real-IP": ip} if ip else {}
    return client.post("/api/study/enroll/code", json=BAD_CODE, headers=headers)


def test_spoofed_headers_are_ignored_without_a_trusted_header(monkeypatch):
    client, _ = _make_client(monkeypatch, require_enrollment=False)
    monkeypatch.delenv("STUDY_TRUSTED_IP_HEADER", raising=False)
    reset_rate_limits()
    for i in range(SHARED_MAX_FAILURES):
        client.post(
            "/api/study/enroll/code",
            json=BAD_CODE,
            headers={"X-Forwarded-For": f"1.2.3.{i}", "X-Real-IP": f"4.5.6.{i}"},
        )
    resp = client.post(
        "/api/study/enroll/code",
        json=BAD_CODE,
        headers={"X-Forwarded-For": "9.9.9.9", "X-Real-IP": "8.8.8.8"},
    )
    assert resp.status_code == 429


def test_one_visitor_cannot_lock_out_everyone_without_a_trusted_header(monkeypatch):
    client, _ = _make_client(monkeypatch, require_enrollment=False)
    monkeypatch.delenv("STUDY_TRUSTED_IP_HEADER", raising=False)
    reset_rate_limits()
    for _ in range(VISITOR_MAX_FAILURES):
        _wrong(client)
    assert _wrong(client).status_code == 404


def test_visitor_is_locked_out_for_five_minutes_after_ten_wrong_codes(monkeypatch):
    client, _ = _make_client(monkeypatch, require_enrollment=False)
    monkeypatch.setenv("STUDY_TRUSTED_IP_HEADER", "x-real-ip")
    reset_rate_limits()
    now = [1_000_000.0]
    monkeypatch.setattr(enrollment.time, "time", lambda: now[0])

    for _ in range(VISITOR_MAX_FAILURES - 1):
        assert _wrong(client, "1.1.1.1").status_code == 404
    assert _wrong(client, "1.1.1.1").status_code == 404  # the 10th starts the wait

    locked = _wrong(client, "1.1.1.1")
    assert locked.status_code == 429
    assert locked.json()["detail"]["retry_after_seconds"] == LOCKOUT_SECONDS

    # Another doctor is not affected.
    assert _wrong(client, "2.2.2.2").status_code == 404

    now[0] += LOCKOUT_SECONDS - 60
    assert _wrong(client, "1.1.1.1").json()["detail"]["retry_after_seconds"] == 60

    now[0] += 60
    assert _wrong(client, "1.1.1.1").status_code == 404
