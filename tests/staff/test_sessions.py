from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from secondlook.staff.models import StaffAccount
from secondlook.staff.sessions import (
    create_session_tokens,
    csrf_for,
    csrf_matches,
    insert_session,
    resolve_session,
    revoke_session,
    touch_session,
)


@pytest.mark.integration
def test_session_resolve_touch_and_revoke(pg_session):
    account = StaffAccount(
        id=__import__("uuid").uuid4(),
        login_email="sess@example.com",
        display_name="S",
        role="doctor",
        password_hash="scrypt$1$1$1$AQ$AQ",
        is_active=True,
        failed_attempts=0,
        locked_until=None,
        created_at=datetime.now(UTC),
        last_login_at=None,
    )
    pg_session.add(account)
    pg_session.flush()
    raw, csrf = create_session_tokens()
    row = insert_session(pg_session, account.id, raw_token=raw, csrf_token=csrf)
    pg_session.commit()
    resolved = resolve_session(pg_session, raw)
    assert resolved is not None
    assert csrf_matches(row, csrf)
    touched = touch_session(pg_session, row)
    # The CSRF token is stable for the session (multi-tab safe) and derived
    # from the session token, so it survives a reload without being stored.
    assert csrf_matches(touched, csrf)
    assert csrf == csrf_for(raw)
    assert not csrf_matches(touched, csrf_for("some-other-session"))
    revoke_session(pg_session, touched)
    pg_session.commit()
    assert resolve_session(pg_session, raw) is None


@pytest.mark.integration
def test_session_idle_expiry(pg_session):
    account = StaffAccount(
        id=__import__("uuid").uuid4(),
        login_email="idle@example.com",
        display_name="I",
        role="doctor",
        password_hash="scrypt$1$1$1$AQ$AQ",
        is_active=True,
        failed_attempts=0,
        locked_until=None,
        created_at=datetime.now(UTC),
        last_login_at=None,
    )
    pg_session.add(account)
    pg_session.flush()
    raw, csrf = create_session_tokens()
    row = insert_session(pg_session, account.id, raw_token=raw, csrf_token=csrf)
    row.last_seen_at = datetime.now(UTC) - timedelta(hours=1)
    pg_session.commit()
    assert resolve_session(pg_session, raw) is None


def test_activity_touch_is_throttled_but_moves_the_idle_window():
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    class _Db:
        flushes = 0

        def flush(self):
            self.flushes += 1

    db = _Db()
    recent = SimpleNamespace(last_seen_at=datetime.now(UTC) - timedelta(seconds=5))
    touch_session(db, recent, force=False)
    assert db.flushes == 0  # touched seconds ago: no write

    stale = SimpleNamespace(last_seen_at=datetime.now(UTC) - timedelta(minutes=5))
    before = stale.last_seen_at
    touch_session(db, stale, force=False)
    assert stale.last_seen_at > before and db.flushes == 1
