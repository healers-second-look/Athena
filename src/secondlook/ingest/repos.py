"""Protocols for offline-testable ingest persistence."""

from __future__ import annotations

import uuid
from typing import Protocol

from secondlook.case.models import CaseEvent, ProposedEvent, SourceDocument


class EventsRepo(Protocol):
    """Read-only access to committed case events."""

    def list_events(self, case_id: uuid.UUID) -> list[CaseEvent]: ...


class IntakeRepo(Protocol):
    """Document and proposal persistence for ingest."""

    def add_source_document(
        self,
        case_id: uuid.UUID,
        *,
        kind: str,
        content_sha256: str,
        deid_version: str,
        redaction_counts: dict,
        deid_text: str | None = None,
        document_type: str | None = None,
        page_offsets: list | None = None,
        ocr_pages: list | None = None,
        status: str = "received",
        status_detail: str | None = None,
        doc_id: uuid.UUID | None = None,
    ) -> SourceDocument: ...

    def set_document_status(
        self,
        document_id: uuid.UUID,
        *,
        status: str,
        status_detail: str | None = None,
        document_type: str | None = None,
    ) -> SourceDocument: ...

    def add_proposals(self, proposals: list[ProposedEvent]) -> list[ProposedEvent]: ...

    def list_proposals(
        self, case_id: uuid.UUID, *, status: str | None = None
    ) -> list[ProposedEvent]: ...

    def get_document(self, document_id: uuid.UUID) -> SourceDocument | None: ...


def pending_proposals_for(case_id: uuid.UUID, intake: IntakeRepo) -> list[ProposedEvent]:
    """Proposals awaiting review (pending or clinician-edited)."""
    out: list[ProposedEvent] = []
    for status in ("pending", "edited"):
        out.extend(intake.list_proposals(case_id, status=status))
    return out


__all__ = ["EventsRepo", "IntakeRepo", "pending_proposals_for"]
