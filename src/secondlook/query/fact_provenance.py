"""Map case events (and optional accepted proposals) to wire-level fact provenance."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from secondlook.query.contracts import FactSourceView

RecordedByKind = Literal["staff", "service", "extractor"]
SourceKind = Literal["document", "doctor", "service", "structured"]


def _recorded_by_kind(recorded_by: str | None) -> RecordedByKind | None:
    if not recorded_by:
        return None
    lower = recorded_by.lower()
    if lower.startswith("staff:"):
        return "staff"
    if lower.startswith("service:") or lower in {"api_key", "manual"}:
        return "service"
    return "extractor"


def _source_kind(
    *,
    source_document: str | None,
    recorded_by: str | None,
    proposal: Any | None,
) -> SourceKind:
    if source_document and source_document.startswith("document:"):
        return "document"
    if proposal is not None:
        extractor = getattr(proposal, "extractor", "") or ""
        if extractor.startswith("structured") or "fhir" in extractor or "vcf" in extractor:
            return "structured"
        if extractor:
            return "service"
    if recorded_by and recorded_by.startswith("staff:"):
        return "doctor"
    return "service"


def _document_id(source_document: str | None) -> str | None:
    if source_document and source_document.startswith("document:"):
        return source_document.split(":", 1)[1]
    return None


def fact_provenance_for_event(
    event,
    *,
    proposal: Any | None = None,
) -> tuple[datetime | None, FactSourceView]:
    """Build occurred_at + source for one confirmed fact tied to a case event."""
    occurred_at = getattr(event, "occurred_at", None)
    source_document = getattr(event, "source_document", None)
    recorded_by = getattr(event, "recorded_by", None)
    kind = _source_kind(
        source_document=source_document,
        recorded_by=recorded_by,
        proposal=proposal,
    )
    proposal_id = str(proposal.id) if proposal is not None else None
    document_id = _document_id(source_document)
    if proposal is not None and document_id is None:
        doc_id = getattr(proposal, "document_id", None)
        if doc_id is not None:
            document_id = str(doc_id)
    source = FactSourceView(
        kind=kind,
        document_id=document_id,
        proposal_id=proposal_id,
        recorded_by_kind=_recorded_by_kind(recorded_by),
        recorded_by_id=recorded_by.split(":", 1)[1] if recorded_by and ":" in recorded_by else None,
        extractor=getattr(proposal, "extractor", None) if proposal is not None else None,
    )
    return occurred_at, source
