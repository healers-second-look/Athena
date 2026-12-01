"""Persist Ask Athena question threads (display fields only)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from secondlook.agent.contract import Claim
from secondlook.agent.loop import AgentResult
from secondlook.agent.verify import DroppedClaim
from secondlook.case.models import CaseThread, CaseThreadTurn

_SOURCE_KEYS = (
    "title",
    "summary",
    "evidence_level",
    "citation_url",
    "kind",
    "gene",
    "variant",
    "drug",
    "disease",
)
_SUMMARY_MAX = 400


def _trim_summary(text: str) -> str:
    if len(text) <= _SUMMARY_MAX:
        return text
    return text[: _SUMMARY_MAX - 1] + "…"


def sources_for_storage(source_items: dict[str, object]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for sid, raw in source_items.items():
        if not isinstance(raw, dict):
            continue
        entry: dict[str, Any] = {}
        for key in _SOURCE_KEYS:
            val = raw.get(key)
            if val is None and key == "summary":
                val = raw.get("text")
            if val is None:
                continue
            if key == "summary":
                entry[key] = _trim_summary(str(val))
            else:
                entry[key] = val
        kind_val = raw.get("kind") or raw.get("source_kind")
        if kind_val is not None:
            entry.setdefault("kind", kind_val)
        entry.setdefault("title", str(raw.get("title") or sid))
        out[sid] = entry
    return out


def claims_for_storage(claims: tuple[Claim, ...]) -> list[dict[str, Any]]:
    return [{"text": c.text, "source_ids": list(c.source_ids)} for c in claims]


class ThreadStore:
    def __init__(self, session: Session):
        self._session = session

    def create_thread(
        self,
        case_id: uuid.UUID,
        *,
        staff_id: uuid.UUID | None,
        title: str,
    ) -> CaseThread:
        row = CaseThread(
            id=uuid.uuid4(),
            case_id=case_id,
            staff_id=staff_id,
            title=title[:80],
            created_at=datetime.now(UTC),
        )
        self._session.add(row)
        self._session.flush()
        return row

    def get_thread(self, thread_id: uuid.UUID) -> CaseThread | None:
        return self._session.get(CaseThread, thread_id)

    def list_threads(self, case_id: uuid.UUID) -> list[CaseThread]:
        stmt = (
            select(CaseThread)
            .where(CaseThread.case_id == case_id)
            .order_by(CaseThread.created_at.desc())
        )
        return list(self._session.scalars(stmt))

    def append_turns(
        self,
        thread_id: uuid.UUID,
        *,
        question: str,
        result: AgentResult,
        model_profile: str,
    ) -> tuple[CaseThreadTurn, CaseThreadTurn]:
        now = datetime.now(UTC)
        doctor = CaseThreadTurn(
            id=uuid.uuid4(),
            thread_id=thread_id,
            role="doctor",
            text=question,
            claims=None,
            dropped_count=None,
            refusal=None,
            sources=None,
            trace_id=None,
            model_profile=None,
            cost_usd=None,
            created_at=now,
        )
        athena = CaseThreadTurn(
            id=uuid.uuid4(),
            thread_id=thread_id,
            role="athena",
            text=result.answer,
            claims=claims_for_storage(result.claims),
            dropped_count=len(result.dropped_claims),
            refusal=result.refusal,
            sources=sources_for_storage(
                {k: v for k, v in result.sources.items() if isinstance(v, dict)}
            ),
            trace_id=result.trace_id,
            model_profile=model_profile,
            cost_usd=result.cost_usd,
            created_at=now,
        )
        self._session.add(doctor)
        self._session.add(athena)
        self._session.flush()
        return doctor, athena

    def list_turns(self, thread_id: uuid.UUID) -> list[CaseThreadTurn]:
        stmt = (
            select(CaseThreadTurn)
            .where(CaseThreadTurn.thread_id == thread_id)
            .order_by(CaseThreadTurn.created_at)
        )
        return list(self._session.scalars(stmt))


def dropped_for_api(dropped: tuple[DroppedClaim, ...]) -> list[dict[str, str]]:
    return [{"reason": d.reason, "text": d.claim.text} for d in dropped]


__all__ = [
    "ThreadStore",
    "claims_for_storage",
    "dropped_for_api",
    "sources_for_storage",
]
