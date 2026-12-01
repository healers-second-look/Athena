"""Case list queries for the doctor workspace (access-filtered, aggregated)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from secondlook.case.models import Case, CaseEvent, ProposedEvent, SourceDocument
from secondlook.staff.models import CaseAccess, CaseSeen

FilterKind = Literal["all", "needs_review", "new_changes"]


@dataclass(frozen=True, slots=True)
class CaseListCounts:
    pending_proposals: int
    conflicts: int
    unseen_changes: int


@dataclass(frozen=True, slots=True)
class CaseListRow:
    id: uuid.UUID
    label: str
    cancer_type: str
    stage: str | None
    age_years: int | None
    created_at: datetime
    last_activity_at: datetime
    counts: CaseListCounts
    needs_review: bool


def _pending_statuses() -> tuple[str, ...]:
    return ("pending", "edited")


def list_cases_for_principal(
    session: Session,
    *,
    principal_kind: str,
    staff_id: uuid.UUID | None,
    admin: bool,
    q: str | None = None,
    filter_kind: FilterKind = "all",
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[CaseListRow], str | None]:
    """Return up to `limit` accessible cases with review counts (bounded query count)."""
    limit = max(1, min(limit, 100))

    case_ids: set[uuid.UUID] | None = None
    if principal_kind == "staff" and not admin and staff_id is not None:
        access_rows = session.scalars(
            select(CaseAccess.case_id).where(CaseAccess.staff_id == staff_id)
        )
        case_ids = set(access_rows)
        if not case_ids:
            return [], None

    base = select(Case)
    if case_ids is not None:
        base = base.where(Case.id.in_(case_ids))

    if q and q.strip():
        needle = f"%{q.strip()}%"
        base = base.where(
            or_(
                Case.label.ilike(needle),
                Case.cancer_type.ilike(needle),
            )
        )

    if cursor:
        try:
            cursor_id = uuid.UUID(cursor)
        except ValueError:
            cursor_id = None
        if cursor_id is not None:
            cursor_case = session.get(Case, cursor_id)
            if cursor_case is not None:
                base = base.where(
                    or_(
                        Case.created_at > cursor_case.created_at,
                        and_(Case.created_at == cursor_case.created_at, Case.id > cursor_id),
                    )
                )

    base = base.order_by(Case.created_at, Case.id).limit(limit + 1)
    cases = list(session.scalars(base))
    if len(cases) > limit:
        next_cursor = str(cases[limit - 1].id)
        cases = cases[:limit]
    else:
        next_cursor = None

    if not cases:
        return [], next_cursor

    ids = [c.id for c in cases]

    pending_sq = (
        select(
            ProposedEvent.case_id.label("case_id"),
            func.count().filter(ProposedEvent.status == "pending").label("pending"),
            func.count()
            .filter(
                ProposedEvent.status.in_(_pending_statuses()),
                ProposedEvent.conflict.is_not(None),
            )
            .label("conflicts"),
        )
        .where(ProposedEvent.case_id.in_(ids))
        .group_by(ProposedEvent.case_id)
    )
    pending_map = {
        row.case_id: (int(row.pending or 0), int(row.conflicts or 0))
        for row in session.execute(pending_sq)
    }

    activity_union = union_all(
        select(CaseEvent.case_id, CaseEvent.recorded_at.label("at")).where(
            CaseEvent.case_id.in_(ids)
        ),
        select(ProposedEvent.case_id, ProposedEvent.created_at).where(
            ProposedEvent.case_id.in_(ids)
        ),
        select(SourceDocument.case_id, SourceDocument.created_at).where(
            SourceDocument.case_id.in_(ids)
        ),
    ).subquery()
    activity_stmt = select(
        activity_union.c.case_id,
        func.max(activity_union.c.at).label("last_at"),
    ).group_by(activity_union.c.case_id)
    activity: dict[uuid.UUID, datetime] = {
        row.case_id: row.last_at for row in session.execute(activity_stmt)
    }

    unseen_counts: dict[uuid.UUID, int] = dict.fromkeys(ids, 0)
    if staff_id is not None:

        def _unseen_part(model, ts_col):
            return (
                select(model.case_id.label("case_id"), literal(1).label("n"))
                .where(model.case_id.in_(ids))
                .join(
                    CaseSeen,
                    and_(
                        CaseSeen.case_id == model.case_id,
                        CaseSeen.staff_id == staff_id,
                    ),
                    isouter=True,
                )
                .where(
                    or_(
                        CaseSeen.seen_at.is_(None),
                        ts_col > CaseSeen.seen_at,
                    )
                )
            )

        unseen_union = union_all(
            _unseen_part(CaseEvent, CaseEvent.recorded_at),
            _unseen_part(ProposedEvent, ProposedEvent.created_at),
            _unseen_part(SourceDocument, SourceDocument.created_at),
        ).subquery()
        unseen_stmt = select(
            unseen_union.c.case_id,
            func.count(),
        ).group_by(unseen_union.c.case_id)
        for case_id, count in session.execute(unseen_stmt):
            unseen_counts[case_id] = int(count)

    rows: list[CaseListRow] = []
    for case in cases:
        pending, conflicts = pending_map.get(case.id, (0, 0))
        unseen = unseen_counts.get(case.id, 0)
        needs_review = pending > 0 or conflicts > 0
        if filter_kind == "needs_review" and not needs_review:
            continue
        if filter_kind == "new_changes" and unseen <= 0:
            continue

        last_at = activity.get(case.id, case.created_at)
        rows.append(
            CaseListRow(
                id=case.id,
                label=case.label,
                cancer_type=case.cancer_type,
                stage=case.stage,
                age_years=case.age_years,
                created_at=case.created_at,
                last_activity_at=last_at,
                counts=CaseListCounts(
                    pending_proposals=pending,
                    conflicts=conflicts,
                    unseen_changes=unseen,
                ),
                needs_review=needs_review,
            )
        )

    return rows, next_cursor


__all__ = ["CaseListRow", "FilterKind", "list_cases_for_principal"]
