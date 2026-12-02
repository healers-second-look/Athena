from __future__ import annotations

import pytest

from secondlook.staff.store import StaffStore


@pytest.mark.integration
def test_lockout_after_five_failures(pg_session):
    store = StaffStore(pg_session)
    account = store.create_account(
        email="doc@example.com",
        display_name="Doc",
        role="doctor",
        password="ValidPassphrase9",
    )
    pg_session.commit()
    for _ in range(5):
        _, err = store.verify_login("doc@example.com", "wrong")
        assert err == "invalid"
    pg_session.commit()
    refreshed = store.get_by_id(account.id)
    assert refreshed is not None
    assert refreshed.locked_until is not None
    _, err = store.verify_login("doc@example.com", "ValidPassphrase9")
    assert err == "locked"
