from __future__ import annotations

import time

from secondlook.staff.passwords import (
    dummy_password_hash,
    hash_password,
    password_policy_violation,
    verify_password,
)


def test_hash_and_verify_round_trip():
    raw = "Correct-Horse-Battery-Staple!"
    encoded = hash_password(raw)
    assert encoded.startswith("scrypt$")
    assert verify_password(raw, encoded)
    assert not verify_password("wrong", encoded)


def test_malformed_hash_rejected():
    assert not verify_password("x", "not-a-real-hash")


def test_unknown_user_uses_dummy_hash_path():
    assert not verify_password("password", None)
    start = time.perf_counter()
    verify_password("password", None)
    elapsed_unknown = time.perf_counter() - start
    encoded = hash_password("Known-Good-Passphrase1")
    start = time.perf_counter()
    verify_password("wrong", encoded)
    elapsed_known = time.perf_counter() - start
    assert elapsed_unknown / max(elapsed_known, 1e-6) < 5.0


def test_policy_rejects_short_and_single_class():
    assert password_policy_violation("short") is not None
    assert password_policy_violation("aaaaaaaaaaaa") is not None
    assert password_policy_violation("ValidPassphrase9") is None


def test_dummy_hash_is_well_formed():
    assert verify_password("anything", dummy_password_hash()) is False


def test_production_cost_hashes_and_verifies(monkeypatch):
    """The test suite lowers scrypt's cost for speed; this checks the real
    production setting works too (it needs more than OpenSSL's 32 MiB default)."""
    import importlib

    import secondlook.staff.passwords as pw

    monkeypatch.setenv("ATHENA_PASSWORD_SCRYPT_N", str(2**15))
    pw = importlib.reload(pw)
    try:
        hashed = pw.hash_password("Correct-Horse-Battery-9")
        assert pw.verify_password("Correct-Horse-Battery-9", hashed)
        assert not pw.verify_password("wrong-password-123", hashed)
    finally:
        monkeypatch.undo()
        importlib.reload(pw)
