"""In-memory proposal drafts from structured ingest (no database writes)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from secondlook.case.models import ProposedEvent
from secondlook.case.payloads import PayloadError, validate_payload

GENERATOR_VERSION = "ingest.structured/1"
STRUCTURED_EXTRACTOR = "structured"

MAX_INGEST_BYTES = 25 * 1024 * 1024
MAX_INGEST_RECORDS = 50_000


@dataclass(frozen=True)
class ProposalDraft:
    """One validated-ready clinical fact extracted deterministically from structured input."""

    event_type: str
    payload: dict[str, Any]
    field_confidences: dict[str, float]
    evidence_spans: dict[str, dict[str, Any]]
    extractor: str
    generator_version: str
    occurred_at: str | None = None
    conflict: dict[str, Any] | None = None

    def to_model(self, case_id: uuid.UUID, document_id: uuid.UUID) -> ProposedEvent:
        """Build a pending `ProposedEvent` for `IntakeStore.add_proposals`."""
        return ProposedEvent(
            id=uuid.uuid4(),
            case_id=case_id,
            document_id=document_id,
            event_type=self.event_type,
            payload=dict(self.payload),
            field_confidences=dict(self.field_confidences),
            evidence_spans=dict(self.evidence_spans),
            extractor=self.extractor,
            generator_version=self.generator_version,
            status="pending",
            occurred_on=self.occurred_at,
            conflict=dict(self.conflict) if self.conflict else None,
            created_at=datetime.now(UTC),
        )


@dataclass(frozen=True)
class ParseReport:
    """Structured parse outcome: drafts plus skip counts and PHI-free warnings."""

    drafts: tuple[ProposalDraft, ...]
    skipped: dict[str, int]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class TextAttachment:
    """Raw clinical text from FHIR that must be de-identified by the caller."""

    ref: str
    text: str
    requires_deidentification: bool = True


@dataclass(frozen=True)
class FhirParseResult:
    """FHIR bundle parse: event drafts, optional attachments, and demographics hints."""

    report: ParseReport
    attachments: tuple[TextAttachment, ...]
    age_years: int | None


def _increment(skipped: dict[str, int], reason: str) -> None:
    skipped[reason] = skipped.get(reason, 0) + 1


def try_add_draft(
    drafts: list[ProposalDraft],
    skipped: dict[str, int],
    *,
    event_type: str,
    payload: dict[str, Any],
    field_confidences: dict[str, float],
    evidence_spans: dict[str, dict[str, Any]],
    extractor: str = STRUCTURED_EXTRACTOR,
    generator_version: str = GENERATOR_VERSION,
    occurred_at: str | None = None,
) -> None:
    """Validate payload; on success append a draft, on failure count and drop."""
    try:
        normalised = validate_payload(event_type, payload)
    except PayloadError:
        _increment(skipped, "payload_validation_failed")
        return
    drafts.append(
        ProposalDraft(
            event_type=event_type,
            payload=normalised,
            field_confidences=field_confidences,
            evidence_spans=evidence_spans,
            extractor=extractor,
            generator_version=generator_version,
            occurred_at=occurred_at,
            conflict=None,
        )
    )


def merge_reports(reports: list[ParseReport]) -> ParseReport:
    """Combine multiple parse reports (e.g. per-resource FHIR passes)."""
    drafts: list[ProposalDraft] = []
    skipped: dict[str, int] = {}
    warnings: list[str] = []
    for report in reports:
        drafts.extend(report.drafts)
        for reason, count in report.skipped.items():
            skipped[reason] = skipped.get(reason, 0) + count
        warnings.extend(report.warnings)
    return ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=tuple(warnings))


def check_input_limits(
    data: bytes | str,
    *,
    record_count: int,
) -> str | None:
    """Return a PHI-free error message when limits are exceeded, else None."""
    size = len(data) if isinstance(data, bytes) else len(data.encode("utf-8"))
    if size > MAX_INGEST_BYTES:
        return "input exceeds maximum file size"
    if record_count > MAX_INGEST_RECORDS:
        return "input exceeds maximum record count"
    return None


__all__ = [
    "FhirParseResult",
    "GENERATOR_VERSION",
    "MAX_INGEST_BYTES",
    "MAX_INGEST_RECORDS",
    "ParseReport",
    "ProposalDraft",
    "STRUCTURED_EXTRACTOR",
    "TextAttachment",
    "check_input_limits",
    "merge_reports",
    "try_add_draft",
]
