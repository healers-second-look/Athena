"""Staff password hashing (stdlib scrypt) and policy checks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets

SCRYPT_N = int(os.environ.get("ATHENA_PASSWORD_SCRYPT_N", str(2**15)))
SCRYPT_R = 8
SCRYPT_P = 1
DERIVED_KEY_LEN = 32

_DUMMY_SALT = b"\x00" * 16
_dummy_cached: str | None = None


def _maxmem(n: int, r: int, p: int) -> int:
    """Memory scrypt needs (128·r·(n + p + 2) bytes) plus headroom. OpenSSL's
    default cap is 32 MiB, which the production cost (n=2**15, r=8) exceeds."""
    return 128 * r * (n + p + 2) + (8 << 20)


def dummy_password_hash() -> str:
    """Lazily built scrypt hash used when the account is unknown (timing-safe path)."""
    global _dummy_cached
    if _dummy_cached is None:
        derived = hashlib.scrypt(
            b"dummy-password-for-timing",
            salt=_DUMMY_SALT,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=DERIVED_KEY_LEN,
            maxmem=_maxmem(SCRYPT_N, SCRYPT_R, SCRYPT_P),
        )
        salt_b64 = base64.urlsafe_b64encode(_DUMMY_SALT).decode("ascii")
        hash_b64 = base64.urlsafe_b64encode(derived).decode("ascii")
        _dummy_cached = f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${hash_b64}"
    return _dummy_cached


_MIN_LENGTH = 12


def password_policy_violation(password: str) -> str | None:
    """Return a short error message when ``password`` fails policy, else ``None``."""
    if len(password) < _MIN_LENGTH:
        return f"password must be at least {_MIN_LENGTH} characters"
    classes = 0
    if re.search(r"[a-z]", password):
        classes += 1
    if re.search(r"[A-Z]", password):
        classes += 1
    if re.search(r"\d", password):
        classes += 1
    if re.search(r"[^a-zA-Z0-9]", password):
        classes += 1
    if classes < 2:
        return "password must use at least two character classes (letters, digits, symbols)"
    return None


def hash_password(password: str) -> str:
    violation = password_policy_violation(password)
    if violation:
        raise ValueError(violation)
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=DERIVED_KEY_LEN,
        maxmem=_maxmem(SCRYPT_N, SCRYPT_R, SCRYPT_P),
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    hash_b64 = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${hash_b64}"


def _scrypt_verify(password: str, encoded: str) -> bool:
    try:
        _prefix, n_s, r_s, p_s, salt_b64, hash_b64 = encoded.split("$")
        if _prefix != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(hash_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
        maxmem=_maxmem(n, r, p),
    )
    return hmac.compare_digest(derived, expected)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Verify ``password`` against ``password_hash``; uses a dummy hash when missing."""
    material = password_hash if password_hash else dummy_password_hash()
    return _scrypt_verify(password, material)


__all__ = [
    "dummy_password_hash",
    "hash_password",
    "password_policy_violation",
    "verify_password",
]
