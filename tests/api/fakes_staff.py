"""StaffStore stand-in for offline FastAPI tests."""

from __future__ import annotations

import uuid
from typing import Any


class FakeStaffStore:
    def has_case_access(self, staff_id: uuid.UUID, case_id: uuid.UUID, *, admin: bool) -> bool:
        del staff_id, case_id, admin
        return True

    def maybe_audit_case_read(self, staff_id: uuid.UUID, case_id: uuid.UUID) -> None:
        del staff_id, case_id

    def append_audit(self, **kwargs: Any) -> None:
        del kwargs

    def grant_case_access(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
