"""Staff identity, sessions, case access, and audit — separate from patient data.

Staff tables intentionally carry clinician PII (login email, display name). They
are **not** part of ``secondlook.case.models.ALL_MODELS`` and are exempt from the
no-PHI column pattern that applies to patient-record schema. Patient tables
reference staff only by opaque ids (e.g. ``recorded_by`` text), never copies of
staff identity fields. See POLICY.md §5.4.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

STAFF_ROLES: frozenset[str] = frozenset({"doctor", "admin"})
CASE_ACCESS_ROLES: frozenset[str] = frozenset({"owner", "member"})
ACTOR_KINDS: frozenset[str] = frozenset({"staff", "service"})


class StaffBase(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class StaffAccount(StaffBase):
    __tablename__ = "staff_accounts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    login_email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    failed_attempts: Mapped[int] = mapped_column(nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)


class StaffSession(StaffBase):
    __tablename__ = "staff_sessions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_accounts.id"), nullable=False)
    token_sha256: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    csrf_token_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    user_agent_hash: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_staff_sessions_staff_id", "staff_id"),)


class CaseAccess(StaffBase):
    __tablename__ = "case_access"

    # case_id references cases.id in Alembic; not an ORM FK (separate metadata from patient models).
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_accounts.id"), primary_key=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class CaseSeen(StaffBase):
    __tablename__ = "case_seen"

    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_accounts.id"), primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class AuditLog(StaffBase):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = _uuid_pk()
    at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    actor_kind: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    target_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        Index("ix_audit_log_case_at", "case_id", "at"),
        Index("ix_audit_log_actor_at", "actor_kind", "actor_id", "at"),
    )


STAFF_MODELS: tuple[type[StaffBase], ...] = (
    StaffAccount,
    StaffSession,
    CaseAccess,
    CaseSeen,
    AuditLog,
)

__all__ = [
    "ACTOR_KINDS",
    "CASE_ACCESS_ROLES",
    "STAFF_MODELS",
    "STAFF_ROLES",
    "AuditLog",
    "CaseAccess",
    "CaseSeen",
    "StaffAccount",
    "StaffBase",
    "StaffSession",
]
