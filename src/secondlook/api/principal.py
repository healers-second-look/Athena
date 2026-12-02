"""Request principal: staff session or service API key."""

from __future__ import annotations

import os
import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from secondlook.api.auth import API_KEY_ENV, API_KEY_HEADER, AUTH_DISABLED_ENV
from secondlook.api.db import get_session
from secondlook.staff.sessions import (
    CSRF_HEADER,
    SESSION_COOKIE,
    csrf_matches,
    resolve_session,
    touch_session,
)
from secondlook.staff.store import StaffStore

_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _auth_disabled() -> bool:
    return os.environ.get(AUTH_DISABLED_ENV, "").strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True, slots=True)
class Principal:
    kind: str  # "staff" | "service"
    staff_id: uuid.UUID | None
    role: str


def recorded_by(principal: Principal) -> str | None:
    if principal.kind == "staff" and principal.staff_id is not None:
        return f"staff:{principal.staff_id}"
    return None


def get_staff_store(session: Session = Depends(get_session)) -> StaffStore:
    return StaffStore(session)


def get_principal(
    request: Request,
    session: Session = Depends(get_session),
    x_athena_api_key: str | None = Header(default=None, alias=API_KEY_HEADER),
    x_csrf_token: str | None = Header(default=None, alias=CSRF_HEADER),
) -> Principal:
    if _auth_disabled():
        return Principal(kind="service", staff_id=None, role="service")

    raw_cookie = request.cookies.get(SESSION_COOKIE)
    resolved = resolve_session(session, raw_cookie)
    if resolved is not None:
        if request.method.upper() in _UNSAFE and not csrf_matches(resolved.session, x_csrf_token):
            raise HTTPException(status_code=403, detail="missing or invalid CSRF token")
        # Activity keeps the session alive (rolling idle expiry).
        touch_session(session, resolved.session, force=False)
        return Principal(
            kind="staff",
            staff_id=resolved.staff.id,
            role=resolved.staff.role,
        )

    expected = os.environ.get(API_KEY_ENV)
    if expected and x_athena_api_key and secrets.compare_digest(x_athena_api_key, expected):
        return Principal(kind="service", staff_id=None, role="service")

    raise HTTPException(status_code=401, detail="authentication required")


def assert_case_access(
    principal: Principal,
    case_id: uuid.UUID,
    staff_store: StaffStore,
) -> None:
    if principal.kind == "service":
        return
    if principal.staff_id is None:
        raise HTTPException(status_code=401, detail="authentication required")
    admin = principal.role == "admin"
    if not staff_store.has_case_access(principal.staff_id, case_id, admin=admin):
        raise HTTPException(status_code=404, detail=f"no case with id {case_id}")


PrincipalDep = Annotated[Principal, Depends(get_principal)]

__all__ = [
    "Principal",
    "PrincipalDep",
    "assert_case_access",
    "get_principal",
    "get_staff_store",
    "recorded_by",
]
