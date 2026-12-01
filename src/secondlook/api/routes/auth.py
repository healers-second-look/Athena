"""Staff login, logout, session introspection."""

from __future__ import annotations

import os
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from secondlook.api.db import get_session
from secondlook.api.principal import get_staff_store
from secondlook.staff.sessions import (
    SESSION_COOKIE,
    create_session_tokens,
    csrf_for,
    idle_timeout_seconds,
    insert_session,
    resolve_session,
    revoke_session,
    seconds_until_idle_expiry,
    session_expires_at,
    touch_session,
)
from secondlook.staff.store import StaffStore

router = APIRouter(prefix="/api/auth", tags=["auth"])

_RATE_WINDOW_S = 600
_RATE_MAX = 20
_rate_attempts: dict[str, list[float]] = defaultdict(list)


def _cookie_secure() -> bool:
    return os.environ.get("ATHENA_COOKIE_INSECURE", "").strip() not in {"1", "true", "yes"}


@dataclass(slots=True)
class _RateLimit:
    remaining: int


def _check_rate_limit(client_ip: str) -> _RateLimit:
    now = time.monotonic()
    window_start = now - _RATE_WINDOW_S
    attempts = [t for t in _rate_attempts[client_ip] if t >= window_start]
    _rate_attempts[client_ip] = attempts
    if len(attempts) >= _RATE_MAX:
        raise HTTPException(status_code=429, detail="too many login attempts")
    attempts.append(now)
    return _RateLimit(remaining=_RATE_MAX - len(attempts))


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str


class StaffView(BaseModel):
    id: str
    display_name: str
    role: str


class AuthSessionView(BaseModel):
    staff: StaffView
    csrf_token: str
    expires_at: datetime
    idle_timeout_s: int


class MeResponse(BaseModel):
    staff: StaffView
    csrf_token: str
    seconds_until_idle_expiry: int


def _staff_view(store: StaffStore, staff_id) -> StaffView:
    account = store.get_by_id(staff_id)
    if account is None:
        raise HTTPException(status_code=401, detail="authentication required")
    pub = store.to_public(account)
    return StaffView(id=str(pub.id), display_name=pub.display_name, role=pub.role)


def _set_session_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        httponly=True,
        secure=_cookie_secure(),
        samesite="strict",
        path="/api",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/api")


@router.post("/login", response_model=AuthSessionView)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    staff_store: StaffStore = Depends(get_staff_store),
) -> AuthSessionView:
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(client_ip)
    account, err = staff_store.verify_login(body.email, body.password)
    if err == "locked" and account is not None:
        retry = staff_store.locked_retry_after(account)
        staff_store.append_audit(
            actor_kind="staff",
            actor_id=str(account.id),
            action="auth.login_failed",
            detail={"reason": "locked"},
        )
        raise HTTPException(
            status_code=423,
            detail="account temporarily locked",
            headers={"Retry-After": str(retry)},
        )
    if account is None:
        staff_store.append_audit(
            actor_kind="staff",
            actor_id="unknown",
            action="auth.login_failed",
            detail=None,
        )
        raise HTTPException(status_code=401, detail="invalid credentials")
    raw, csrf = create_session_tokens()
    row = insert_session(
        session,
        account.id,
        raw_token=raw,
        csrf_token=csrf,
        user_agent=request.headers.get("user-agent"),
    )
    staff_store.append_audit(
        actor_kind="staff",
        actor_id=str(account.id),
        action="auth.login",
        detail={"session_id": str(row.id)},
    )
    _set_session_cookie(response, raw)
    pub = staff_store.to_public(account)
    return AuthSessionView(
        staff=StaffView(id=str(pub.id), display_name=pub.display_name, role=pub.role),
        csrf_token=csrf,
        expires_at=session_expires_at(row),
        idle_timeout_s=idle_timeout_seconds(),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    staff_store: StaffStore = Depends(get_staff_store),
) -> dict[str, str]:
    raw = request.cookies.get(SESSION_COOKIE)
    resolved = resolve_session(session, raw)
    if resolved is not None:
        revoke_session(session, resolved.session)
        staff_store.append_audit(
            actor_kind="staff",
            actor_id=str(resolved.staff.id),
            action="auth.logout",
            detail={"session_id": str(resolved.session.id)},
        )
    _clear_session_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=MeResponse)
def me(
    request: Request,
    session: Session = Depends(get_session),
    staff_store: StaffStore = Depends(get_staff_store),
) -> MeResponse:
    raw = request.cookies.get(SESSION_COOKIE)
    resolved = resolve_session(session, raw)
    if resolved is None:
        raise HTTPException(status_code=401, detail="authentication required")
    touch_session(session, resolved.session)
    csrf = csrf_for(raw)
    return MeResponse(
        staff=_staff_view(staff_store, resolved.staff.id),
        csrf_token=csrf,
        seconds_until_idle_expiry=seconds_until_idle_expiry(resolved.session),
    )


@router.post("/refresh", response_model=MeResponse)
def refresh(
    request: Request,
    session: Session = Depends(get_session),
    staff_store: StaffStore = Depends(get_staff_store),
) -> MeResponse:
    raw = request.cookies.get(SESSION_COOKIE)
    resolved = resolve_session(session, raw)
    if resolved is None:
        raise HTTPException(status_code=401, detail="authentication required")
    touch_session(session, resolved.session)
    csrf = csrf_for(raw)
    return MeResponse(
        staff=_staff_view(staff_store, resolved.staff.id),
        csrf_token=csrf,
        seconds_until_idle_expiry=seconds_until_idle_expiry(resolved.session),
    )


__all__ = ["router"]
