"""Staff accounts, login lockout, case access, and append-only audit."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from secondlook.staff.models import (
    STAFF_ROLES,
    AuditLog,
    CaseAccess,
    CaseSeen,
    StaffAccount,
)
from secondlook.staff.passwords import hash_password, verify_password

LOCKOUT_AFTER = 5
LOCKOUT_MINUTES = 15
CASE_READ_AUDIT_WINDOW = timedelta(minutes=10)
PAGE_READ_AUDIT_WINDOW = timedelta(minutes=10)


@dataclass(frozen=True, slots=True)
class StaffPublic:
    id: uuid.UUID
    display_name: str
    role: str


class StaffStore:
    def __init__(self, session: Session):
        self._session = session

    def normalize_email(self, email: str) -> str:
        return email.strip().lower()

    def get_by_email(self, email: str) -> StaffAccount | None:
        normalized = self.normalize_email(email)
        return self._session.scalars(
            select(StaffAccount).where(StaffAccount.login_email == normalized)
        ).first()

    def get_by_id(self, staff_id: uuid.UUID) -> StaffAccount | None:
        return self._session.get(StaffAccount, staff_id)

    def create_account(
        self,
        *,
        email: str,
        display_name: str,
        role: str,
        password: str,
    ) -> StaffAccount:
        if role not in STAFF_ROLES:
            raise ValueError(f"unknown role {role!r}")
        normalized = self.normalize_email(email)
        if self.get_by_email(normalized) is not None:
            raise ValueError("account already exists")
        row = StaffAccount(
            id=uuid.uuid4(),
            login_email=normalized,
            display_name=display_name,
            role=role,
            password_hash=hash_password(password),
            is_active=True,
            failed_attempts=0,
            locked_until=None,
            created_at=datetime.now(UTC),
            last_login_at=None,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def set_password(self, staff_id: uuid.UUID, password: str) -> None:
        account = self.get_by_id(staff_id)
        if account is None:
            raise ValueError("unknown staff")
        account.password_hash = hash_password(password)
        account.failed_attempts = 0
        account.locked_until = None
        self._session.flush()

    def deactivate(self, staff_id: uuid.UUID) -> None:
        account = self.get_by_id(staff_id)
        if account is None:
            raise ValueError("unknown staff")
        account.is_active = False
        self._session.flush()

    def _is_locked(self, account: StaffAccount) -> bool:
        if account.locked_until is None:
            return False
        now = datetime.now(UTC)
        if account.locked_until <= now:
            account.locked_until = None
            account.failed_attempts = 0
            self._session.flush()
            return False
        return True

    def locked_retry_after(self, account: StaffAccount) -> int:
        if account.locked_until is None:
            return 0
        now = datetime.now(UTC)
        return max(0, int((account.locked_until - now).total_seconds()))

    def verify_login(self, email: str, password: str) -> tuple[StaffAccount | None, str]:
        """Return (account, error_code). error_code empty on success."""
        account = self.get_by_email(email)
        if account is not None and self._is_locked(account):
            return account, "locked"
        material = account.password_hash if account else None
        if not verify_password(password, material):
            if account is not None:
                account.failed_attempts += 1
                if account.failed_attempts >= LOCKOUT_AFTER:
                    account.locked_until = datetime.now(UTC) + timedelta(minutes=LOCKOUT_MINUTES)
                self._session.flush()
            return None, "invalid"
        if account is None:
            return None, "invalid"
        if not account.is_active:
            return None, "inactive"
        account.failed_attempts = 0
        account.locked_until = None
        account.last_login_at = datetime.now(UTC)
        self._session.flush()
        return account, ""

    def grant_case_access(
        self,
        case_id: uuid.UUID,
        staff_id: uuid.UUID,
        *,
        role: str = "member",
    ) -> CaseAccess:
        existing = self._session.get(CaseAccess, (case_id, staff_id))
        if existing is not None:
            existing.role = role
            self._session.flush()
            return existing
        row = CaseAccess(
            case_id=case_id,
            staff_id=staff_id,
            role=role,
            granted_at=datetime.now(UTC),
        )
        self._session.add(row)
        self._session.flush()
        return row

    def revoke_case_access(self, case_id: uuid.UUID, staff_id: uuid.UUID) -> bool:
        row = self._session.get(CaseAccess, (case_id, staff_id))
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True

    def has_case_access(self, staff_id: uuid.UUID, case_id: uuid.UUID, *, admin: bool) -> bool:
        if admin:
            return True
        row = self._session.get(CaseAccess, (case_id, staff_id))
        return row is not None

    def list_case_access_for_staff(self, staff_id: uuid.UUID) -> list[CaseAccess]:
        stmt = select(CaseAccess).where(CaseAccess.staff_id == staff_id)
        return list(self._session.scalars(stmt))

    def append_audit(
        self,
        *,
        actor_kind: str,
        actor_id: str,
        action: str,
        case_id: uuid.UUID | None = None,
        target_kind: str | None = None,
        target_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> AuditLog:
        row = AuditLog(
            id=uuid.uuid4(),
            at=datetime.now(UTC),
            actor_kind=actor_kind,
            actor_id=actor_id,
            action=action,
            case_id=case_id,
            target_kind=target_kind,
            target_id=target_id,
            detail=detail,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def mark_case_seen(self, staff_id: uuid.UUID, case_id: uuid.UUID) -> datetime:
        now = datetime.now(UTC)
        row = self._session.get(CaseSeen, (staff_id, case_id))
        if row is None:
            row = CaseSeen(staff_id=staff_id, case_id=case_id, seen_at=now)
            self._session.add(row)
        else:
            row.seen_at = now
        self._session.flush()
        return now

    def get_case_seen_at(self, staff_id: uuid.UUID, case_id: uuid.UUID) -> datetime | None:
        row = self._session.get(CaseSeen, (staff_id, case_id))
        return row.seen_at if row else None

    def maybe_audit_page_read(
        self,
        staff_id: uuid.UUID,
        case_id: uuid.UUID,
        document_id: uuid.UUID,
        page_number: int,
    ) -> None:
        since = datetime.now(UTC) - PAGE_READ_AUDIT_WINDOW
        target = f"{document_id}:{page_number}"
        stmt = (
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.actor_kind == "staff",
                AuditLog.actor_id == str(staff_id),
                AuditLog.action == "document.page.read",
                AuditLog.case_id == case_id,
                AuditLog.target_id == target,
                AuditLog.at >= since,
            )
        )
        if (self._session.scalar(stmt) or 0) > 0:
            return
        self.append_audit(
            actor_kind="staff",
            actor_id=str(staff_id),
            action="document.page.read",
            case_id=case_id,
            target_kind="document_page",
            target_id=target,
            detail=None,
        )

    def maybe_audit_case_read(self, staff_id: uuid.UUID, case_id: uuid.UUID) -> None:
        since = datetime.now(UTC) - CASE_READ_AUDIT_WINDOW
        stmt = (
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.actor_kind == "staff",
                AuditLog.actor_id == str(staff_id),
                AuditLog.action == "case.read",
                AuditLog.case_id == case_id,
                AuditLog.at >= since,
            )
        )
        count = self._session.scalar(stmt) or 0
        if count > 0:
            return
        self.append_audit(
            actor_kind="staff",
            actor_id=str(staff_id),
            action="case.read",
            case_id=case_id,
            target_kind="case",
            target_id=str(case_id),
            detail=None,
        )

    def to_public(self, account: StaffAccount) -> StaffPublic:
        return StaffPublic(id=account.id, display_name=account.display_name, role=account.role)


__all__ = ["StaffPublic", "StaffStore"]
