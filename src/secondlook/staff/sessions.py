"""Opaque session tokens (cookie-held); only SHA-256 digests are stored."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from secondlook.staff.models import StaffAccount, StaffSession

SESSION_COOKIE = "athena_session"
CSRF_HEADER = "X-CSRF-Token"

_IDLE_MINUTES = int(os.environ.get("ATHENA_SESSION_IDLE_MINUTES", "30"))
_MAX_HOURS = int(os.environ.get("ATHENA_SESSION_MAX_HOURS", "12"))


def _idle_delta() -> timedelta:
    return timedelta(minutes=_IDLE_MINUTES)


def _absolute_delta() -> timedelta:
    return timedelta(hours=_MAX_HOURS)


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ResolvedSession:
    session: StaffSession
    staff: StaffAccount


_CSRF_CONTEXT = b"athena-csrf-v1"
# How often a request may move the idle window forward (avoids a write per request).
_TOUCH_INTERVAL = timedelta(seconds=60)


def csrf_for(raw_token: str) -> str:
    """The session's CSRF token, derived from the (HttpOnly) session token.

    It is stable for the whole session, so several tabs and in-flight requests
    all hold a valid token, and it can be handed back after a page reload
    without storing it: a cross-site attacker cannot read the cookie, so it
    cannot compute this value.
    """
    return hmac.new(raw_token.encode("utf-8"), _CSRF_CONTEXT, hashlib.sha256).hexdigest()


def create_session_tokens() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, csrf_for(raw)


def insert_session(
    db: Session,
    staff_id: uuid.UUID,
    *,
    raw_token: str,
    csrf_token: str,
    user_agent: str | None = None,
) -> StaffSession:
    now = datetime.now(UTC)
    expires = now + _absolute_delta()
    ua_hash = _sha256_hex(user_agent) if user_agent else None
    row = StaffSession(
        id=uuid.uuid4(),
        staff_id=staff_id,
        token_sha256=_sha256_hex(raw_token),
        csrf_token_sha256=_sha256_hex(csrf_token),
        created_at=now,
        expires_at=expires,
        last_seen_at=now,
        revoked_at=None,
        user_agent_hash=ua_hash,
    )
    db.add(row)
    db.flush()
    return row


def resolve_session(db: Session, raw_token: str | None) -> ResolvedSession | None:
    if not raw_token:
        return None
    digest = _sha256_hex(raw_token)
    stmt = (
        select(StaffSession, StaffAccount)
        .join(StaffAccount, StaffAccount.id == StaffSession.staff_id)
        .where(StaffSession.token_sha256 == digest)
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    session, staff = row
    now = datetime.now(UTC)
    if session.revoked_at is not None or session.expires_at <= now:
        return None
    idle_limit = session.last_seen_at + _idle_delta()
    if idle_limit <= now:
        return None
    if not staff.is_active:
        return None
    return ResolvedSession(session=session, staff=staff)


def touch_session(db: Session, session: StaffSession, *, force: bool = True) -> StaffSession:
    """Move the idle window forward. Without `force`, only when the last touch
    is older than a minute, so ordinary requests keep a working session alive
    without a database write on every call. The CSRF token never changes."""
    now = datetime.now(UTC)
    if force or session.last_seen_at + _TOUCH_INTERVAL <= now:
        session.last_seen_at = now
        db.flush()
    return session


def csrf_matches(session: StaffSession, csrf_header: str | None) -> bool:
    if not csrf_header:
        return False
    return hmac.compare_digest(session.csrf_token_sha256, _sha256_hex(csrf_header))


def revoke_session(db: Session, session: StaffSession) -> None:
    session.revoked_at = datetime.now(UTC)
    db.flush()


def revoke_all_for_staff(db: Session, staff_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    stmt = select(StaffSession).where(
        StaffSession.staff_id == staff_id,
        StaffSession.revoked_at.is_(None),
    )
    rows = list(db.scalars(stmt))
    for row in rows:
        row.revoked_at = now
    db.flush()
    return len(rows)


def seconds_until_idle_expiry(session: StaffSession) -> int:
    now = datetime.now(UTC)
    idle_end = session.last_seen_at + _idle_delta()
    return max(0, int((idle_end - now).total_seconds()))


def idle_timeout_seconds() -> int:
    return int(_idle_delta().total_seconds())


def session_expires_at(session: StaffSession) -> datetime:
    return session.expires_at


__all__ = [
    "CSRF_HEADER",
    "ResolvedSession",
    "SESSION_COOKIE",
    "create_session_tokens",
    "csrf_matches",
    "idle_timeout_seconds",
    "insert_session",
    "resolve_session",
    "revoke_all_for_staff",
    "revoke_session",
    "seconds_until_idle_expiry",
    "session_expires_at",
    "touch_session",
]
