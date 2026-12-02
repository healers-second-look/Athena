"""Repository for intake tables (source documents, proposed events).

Kept separate from `CaseStore` so the case memory store stays focused on the
append-only event log and clinical workflow tables.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from secondlook.case.models import (
    PROPOSAL_EDIT_MODES,
    PROPOSAL_EXTRACTORS,
    PROPOSAL_STATUSES,
    SOURCE_DOCUMENT_KINDS,
    SOURCE_DOCUMENT_STATUSES,
    CaseEvent,
    ProposalEdit,
    ProposedEvent,
    SourceDocument,
    SourceDocumentPage,
)
from secondlook.case.payloads import PayloadError, validate_payload
from secondlook.case.store import CaseStore


class IntakeStore:
    """CRUD for documents and proposals; accept commits via `CaseStore.append_event`."""

    def __init__(self, session: Session, case_store: CaseStore | None = None):
        self._session = session
        self._case_store = case_store or CaseStore(session)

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
    ) -> SourceDocument:
        if kind not in SOURCE_DOCUMENT_KINDS:
            raise ValueError(f"unknown document kind {kind!r}")
        if status not in SOURCE_DOCUMENT_STATUSES:
            raise ValueError(f"unknown document status {status!r}")
        stmt = select(SourceDocument).where(
            SourceDocument.case_id == case_id,
            SourceDocument.content_sha256 == content_sha256,
        )
        existing = self._session.scalars(stmt).first()
        if existing is not None:
            return existing
        doc = SourceDocument(
            id=doc_id or uuid.uuid4(),
            case_id=case_id,
            kind=kind,
            document_type=document_type,
            content_sha256=content_sha256,
            deid_text=deid_text,
            deid_version=deid_version,
            redaction_counts=redaction_counts,
            page_offsets=page_offsets,
            ocr_pages=ocr_pages,
            status=status,
            status_detail=status_detail,
            created_at=datetime.now(UTC),
        )
        self._session.add(doc)
        self._session.flush()
        return doc

    def get_document(self, document_id: uuid.UUID) -> SourceDocument | None:
        return self._session.get(SourceDocument, document_id)

    def list_documents(self, case_id: uuid.UUID) -> list[SourceDocument]:
        stmt = (
            select(SourceDocument)
            .where(SourceDocument.case_id == case_id)
            .order_by(SourceDocument.created_at)
        )
        return list(self._session.scalars(stmt))

    def set_page_image_refusals(
        self,
        document_id: uuid.UUID,
        refusals: dict[str, int],
    ) -> None:
        doc = self._session.get(SourceDocument, document_id)
        if doc is None:
            raise ValueError(f"no document with id {document_id}")
        doc.page_image_refusals = refusals or None
        self._session.flush()

    def list_document_pages(self, document_id: uuid.UUID) -> list[SourceDocumentPage]:
        stmt = (
            select(SourceDocumentPage)
            .where(SourceDocumentPage.document_id == document_id)
            .order_by(SourceDocumentPage.page_number)
        )
        return list(self._session.scalars(stmt))

    def get_document_page(
        self, document_id: uuid.UUID, page_number: int
    ) -> SourceDocumentPage | None:
        return self._session.get(SourceDocumentPage, (document_id, page_number))

    def set_document_status(
        self,
        document_id: uuid.UUID,
        *,
        status: str,
        status_detail: str | None = None,
        document_type: str | None = None,
    ) -> SourceDocument:
        if status not in SOURCE_DOCUMENT_STATUSES:
            raise ValueError(f"unknown document status {status!r}")
        doc = self._session.get(SourceDocument, document_id)
        if doc is None:
            raise ValueError(f"no document with id {document_id}")
        doc.status = status
        if status_detail is not None:
            doc.status_detail = status_detail
        if document_type is not None:
            doc.document_type = document_type
        self._session.flush()
        return doc

    def add_proposals(self, proposals: list[ProposedEvent]) -> list[ProposedEvent]:
        for proposal in proposals:
            if proposal.extractor not in PROPOSAL_EXTRACTORS:
                raise ValueError(f"unknown extractor {proposal.extractor!r}")
            if proposal.status not in PROPOSAL_STATUSES:
                raise ValueError(f"unknown proposal status {proposal.status!r}")
            self._session.add(proposal)
        self._session.flush()
        self._mirror_conflicts(proposals)
        return proposals

    def _mirror_conflicts(self, proposals: list[ProposedEvent]) -> None:
        """Flag the other side of every proposal-vs-proposal conflict too.

        Reconcile flags only the newer draft. Without the mirror, the older fact
        it disagrees with looks conflict-free and could be swiped or bulk-accepted.
        """
        changed = False
        for proposal in proposals:
            conflict = proposal.conflict or {}
            for ref in conflict.get("with", []):
                kind, _, raw_id = str(ref).partition(":")
                if kind != "proposal":
                    continue
                try:
                    other = self._session.get(ProposedEvent, uuid.UUID(raw_id))
                except ValueError:
                    continue
                if other is None or other.id == proposal.id:
                    continue
                existing = dict(other.conflict or {"with": [], "fields": []})
                back_ref = f"proposal:{proposal.id}"
                with_list = sorted({*existing.get("with", []), back_ref})
                fields = sorted({*existing.get("fields", []), *conflict.get("fields", [])})
                if with_list != existing.get("with") or fields != existing.get("fields"):
                    other.conflict = {"with": with_list, "fields": fields}
                    changed = True
        if changed:
            self._session.flush()

    def list_proposals(
        self, case_id: uuid.UUID, *, status: str | None = None
    ) -> list[ProposedEvent]:
        stmt = select(ProposedEvent).where(ProposedEvent.case_id == case_id)
        if status is not None:
            stmt = stmt.where(ProposedEvent.status == status)
        stmt = stmt.order_by(ProposedEvent.created_at)
        return list(self._session.scalars(stmt))

    def get_proposal(self, proposal_id: uuid.UUID) -> ProposedEvent | None:
        return self._session.get(ProposedEvent, proposal_id)

    def record_edit(
        self,
        proposal_id: uuid.UUID,
        *,
        field: str,
        old_value: Any,
        new_value: Any,
        input_mode: str,
    ) -> ProposalEdit:
        if input_mode not in PROPOSAL_EDIT_MODES:
            raise ValueError(f"unknown input_mode {input_mode!r}")
        proposal = self._session.get(ProposedEvent, proposal_id)
        if proposal is None:
            raise ValueError(f"no proposal with id {proposal_id}")
        if proposal.status not in {"pending", "edited"}:
            raise ValueError(f"proposal {proposal_id} is not editable (status={proposal.status})")
        edit = ProposalEdit(
            id=uuid.uuid4(),
            proposal_id=proposal_id,
            field=field,
            old_value=old_value,
            new_value=new_value,
            input_mode=input_mode,
            created_at=datetime.now(UTC),
        )
        payload = dict(proposal.payload)
        payload[field] = new_value
        proposal.payload = payload
        proposal.status = "edited"
        self._session.add(edit)
        self._session.flush()
        return edit

    def reject(self, proposal_id: uuid.UUID, *, reviewer_note: str | None = None) -> ProposedEvent:
        proposal = self._session.get(ProposedEvent, proposal_id)
        if proposal is None:
            raise ValueError(f"no proposal with id {proposal_id}")
        proposal.status = "rejected"
        proposal.reviewer_note = reviewer_note
        proposal.decided_at = datetime.now(UTC)
        self._session.flush()
        return proposal

    def mark_duplicate(
        self, proposal_id: uuid.UUID, *, duplicate_of: str, reviewer_note: str | None = None
    ) -> ProposedEvent:
        proposal = self._session.get(ProposedEvent, proposal_id)
        if proposal is None:
            raise ValueError(f"no proposal with id {proposal_id}")
        proposal.status = "duplicate"
        proposal.duplicate_of = duplicate_of
        proposal.reviewer_note = reviewer_note
        proposal.decided_at = datetime.now(UTC)
        self._session.flush()
        return proposal

    def accept(
        self,
        proposal_id: uuid.UUID,
        *,
        occurred_at: datetime | None = None,
        decided_by_note: str | None = None,
        recorded_by: str | None = None,
    ) -> CaseEvent:
        """Commit a proposal as a case event. `occurred_at` defaults to the
        proposal's own clinical date (`occurred_on`); one of the two is required."""
        proposal = self._session.get(ProposedEvent, proposal_id)
        if proposal is None:
            raise ValueError(f"no proposal with id {proposal_id}")
        if occurred_at is None:
            if not proposal.occurred_on:
                raise ValueError(
                    f"proposal {proposal_id} has no clinical date; pass occurred_at explicitly"
                )
            occurred_at = datetime.fromisoformat(proposal.occurred_on).replace(tzinfo=UTC)
        if proposal.committed_event_id is not None:
            raise ValueError(f"proposal {proposal_id} was already accepted")
        if proposal.status in {"rejected", "duplicate"}:
            raise ValueError(
                f"proposal {proposal_id} cannot be accepted (status={proposal.status})"
            )
        try:
            payload = validate_payload(proposal.event_type, proposal.payload)
        except PayloadError as exc:
            raise ValueError(str(exc)) from exc
        source_document = f"document:{proposal.document_id}"
        event = self._case_store.append_event(
            proposal.case_id,
            event_type=proposal.event_type,
            payload=payload,
            occurred_at=occurred_at,
            source_document=source_document,
            recorded_by=recorded_by if recorded_by is not None else proposal.extractor,
        )
        # Always "accepted" once committed; whether it was edited first is
        # recorded in proposal_edits, not in the status.
        proposal.status = "accepted"
        proposal.committed_event_id = event.id
        proposal.decided_at = datetime.now(UTC)
        if decided_by_note is not None:
            proposal.reviewer_note = decided_by_note
        self._session.flush()
        return event
