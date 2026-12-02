"""Shared intake API helpers: views, accept + projection, document aggregates."""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from datetime import datetime
from typing import Any

from secondlook.api.responses import changeset_for_response
from secondlook.api.schemas import (
    DocumentView,
    ProposalEditView,
    ProposalView,
)
from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import ProposalEdit, ProposedEvent, SourceDocument
from secondlook.case.payloads import PayloadError, validate_payload
from secondlook.case.projection import plan_projection
from secondlook.case.projection_writer import ProjectionFailed, rebuild_case_projection
from secondlook.case.store import CaseStore
from secondlook.query.recent_changes import get_recent_changes

_LOGGER = logging.getLogger(__name__)
_LOW_CONFIDENCE = 0.7
_BULK_MIN_CONFIDENCE = 0.95
#: Computed by the parser from other fields, not read from the source.
_BULK_DERIVED_FIELDS = frozenset({"flag"})


def low_confidence_fields(proposal: ProposedEvent) -> list[str]:
    out: list[str] = []
    for field, conf in (proposal.field_confidences or {}).items():
        span = (proposal.evidence_spans or {}).get(field) or {}
        verified = bool(span.get("verified"))
        if conf < _LOW_CONFIDENCE or not verified:
            out.append(field)
    return sorted(out)


def _edit_view(edit: ProposalEdit) -> ProposalEditView:
    return ProposalEditView(
        field=edit.field,
        old_value=edit.old_value,
        new_value=edit.new_value,
        input_mode=edit.input_mode,
        created_at=edit.created_at,
    )


def proposal_view(proposal: ProposedEvent) -> ProposalView:
    edits = [_edit_view(e) for e in sorted(proposal.edits or [], key=lambda e: e.created_at)]
    return ProposalView(
        id=str(proposal.id),
        document_id=str(proposal.document_id),
        event_type=proposal.event_type,
        payload=dict(proposal.payload),
        field_confidences=dict(proposal.field_confidences or {}),
        evidence_spans=dict(proposal.evidence_spans or {}),
        extractor=proposal.extractor,
        status=proposal.status,
        conflict=dict(proposal.conflict) if proposal.conflict else None,
        duplicate_of=proposal.duplicate_of,
        occurred_on=proposal.occurred_on,
        low_confidence_fields=low_confidence_fields(proposal),
        edits=edits,
    )


def _proposal_counts(proposals: list[ProposedEvent]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for p in proposals:
        counts[p.status] = counts.get(p.status, 0) + 1
    return counts


def document_view(
    doc: SourceDocument,
    *,
    proposals: list[ProposedEvent] | None = None,
) -> DocumentView:
    doc_proposals = proposals if proposals is not None else list(doc.proposals or [])
    conflicts = sum(1 for p in doc_proposals if p.conflict)
    page_count = 0
    if doc.page_offsets:
        page_count = len(doc.page_offsets)
    elif doc.ocr_pages:
        page_count = len(doc.ocr_pages)
    return DocumentView(
        id=str(doc.id),
        kind=doc.kind,
        document_type=doc.document_type,
        status=doc.status,
        status_detail=doc.status_detail,
        redaction_counts=dict(doc.redaction_counts or {}),
        page_count=page_count,
        created_at=doc.created_at,
        proposal_counts=_proposal_counts(doc_proposals),
        conflicts=conflicts,
    )


def _patient_projection_enabled() -> bool:
    return os.environ.get("ATHENA_PATIENT_PROJECTION", "").strip() in {"1", "true", "yes"}


def maybe_rebuild_patient_projection(
    store: CaseStore,
    case_id: uuid.UUID,
    graph: Any,
) -> None:
    if graph is None or not _patient_projection_enabled():
        return
    case = store.get_case(case_id)
    if case is None:
        return
    state = store.derive_state(case_id)
    plan = plan_projection(
        str(case_id),
        state,
        cancer_type=case.cancer_type,
        primary_site=case.primary_site,
        histology=case.histology,
        stage=case.stage,
    )
    try:
        result = rebuild_case_projection(graph, plan)
        _LOGGER.info(
            "patient_projection_rebuilt case_id=%s unmatched_variants=%s unmatched_drugs=%s",
            case_id,
            result.unmatched_variants,
            result.unmatched_drugs,
        )
    except ProjectionFailed as exc:
        _LOGGER.warning("patient_projection_failed case_id=%s error=%s", case_id, exc)


def accept_proposal_with_changes(
    intake: IntakeStore,
    store: CaseStore,
    case_id: uuid.UUID,
    proposal_id: uuid.UUID,
    *,
    occurred_at: datetime | None,
    graph: Any,
    recorded_by: str | None = None,
) -> tuple[ProposalView, dict[str, Any]]:
    intake.accept(proposal_id, occurred_at=occurred_at, recorded_by=recorded_by)
    proposal = intake.get_proposal(proposal_id)
    assert proposal is not None
    changes = changeset_for_response(get_recent_changes(store, case_id, since=None))
    maybe_rebuild_patient_projection(store, case_id, graph)
    return proposal_view(proposal), changes.model_dump()


def merged_payload_validated(
    proposal: ProposedEvent,
    fields: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(proposal.payload)
    for key, value in fields.items():
        merged[key] = value
    try:
        return validate_payload(proposal.event_type, merged)
    except PayloadError as exc:
        raise ValueError(str(exc)) from exc


def bulk_accept_eligible(proposal: ProposedEvent) -> str | None:
    """Why a proposal can't be accepted in bulk, or None when it can.

    Bulk accept is only for structured rows the parser read exactly: the row (or
    FHIR resource) reference must be verified, every stated field must be at or
    above the bulk confidence bar, and there must be a clinical date. Fields the
    parser computes rather than reads (the high/low lab flag) don't count against
    it. One verified row reference covers the row's fields; a field with its own
    span must be verified too. Mirrored in web `reviewUtils.isBulkReady`.
    """
    if proposal.status != "pending":
        return f"status={proposal.status}"
    if proposal.extractor != "structured":
        return "extractor_not_structured"
    if proposal.conflict:
        return "has_conflict"
    spans = proposal.evidence_spans or {}
    if not any(isinstance(s, dict) and s.get("verified") for s in spans.values()):
        return "unverified"
    for field, conf in (proposal.field_confidences or {}).items():
        if field in _BULK_DERIVED_FIELDS:
            continue
        if conf < _BULK_MIN_CONFIDENCE:
            return f"low_confidence:{field}"
        span = spans.get(field)
        if isinstance(span, dict) and not span.get("verified"):
            return f"unverified:{field}"
    if proposal.occurred_on is None:
        return "no_clinical_date"
    return None


def doctor_entries_document_id(intake: IntakeStore, case_id: uuid.UUID) -> uuid.UUID:
    marker = f"doctor-entries:{case_id}".encode()
    content_sha256 = hashlib.sha256(marker).hexdigest()
    existing = None
    for doc in intake.list_documents(case_id):
        if doc.content_sha256 == content_sha256 and doc.kind == "text":
            existing = doc
            break
    if existing is not None:
        return existing.id
    doc = intake.add_source_document(
        case_id,
        kind="text",
        content_sha256=content_sha256,
        deid_version="n/a",
        redaction_counts={},
        deid_text=None,
        status="processed",
        document_type="doctor_entries",
    )
    return doc.id


__all__ = [
    "accept_proposal_with_changes",
    "bulk_accept_eligible",
    "document_view",
    "doctor_entries_document_id",
    "low_confidence_fields",
    "maybe_rebuild_patient_projection",
    "merged_payload_validated",
    "proposal_view",
]
