"""Turn parsed model events into verified ProposalDraft rows."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from secondlook.case.payloads import PayloadError, validate_payload
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.verify import (
    SpanMatch,
    check_value_in_quote,
    quote_sha256,
    verify_quote,
)

_PLACEHOLDER_RE = re.compile(
    r"\[(?:NAME|ID|DOB|PHONE|EMAIL|ADDRESS|AADHAAR|PAN|CLINICIAN|URL|KNOWN)\]",
    re.I,
)

_UNVERIFIED_CAP = 0.3


def _value_has_placeholder(value: object) -> bool:
    if value is None:
        return False
    text = value if isinstance(value, str) else str(value)
    return bool(_PLACEHOLDER_RE.search(text))


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_date_or_none(value: Any) -> str | None:
    """A model-supplied date is kept only if it is a real YYYY-MM-DD date."""
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value.strip()):
        return None
    try:
        date.fromisoformat(value.strip())
    except ValueError:
        return None
    return value.strip()


def events_to_drafts(
    events: list[dict[str, Any]],
    *,
    source_text: str,
    page_offsets: tuple[tuple[int, int, int], ...] | None,
    tolerant_quotes: bool,
    extractor: str,
    generator_version: str,
    dropped: dict[str, int],
    default_page: int | None = None,
    box_for_field: dict[tuple[str, str], tuple[float, float, float, float]] | None = None,
) -> list[ProposalDraft]:
    """Build drafts from model events with deterministic verification."""
    drafts: list[ProposalDraft] = []

    for item in events:
        event_type = item["event_type"]
        occurred_at = _iso_date_or_none(item.get("occurred_at"))

        fields_raw = item.get("fields") or {}
        payload: dict[str, Any] = {}
        field_confidences: dict[str, float] = {}
        evidence_spans: dict[str, dict[str, Any]] = {}

        for field_name, spec in fields_raw.items():
            if not isinstance(spec, dict):
                continue
            value = spec.get("value")
            if _value_has_placeholder(value):
                dropped["placeholder_value"] = dropped.get("placeholder_value", 0) + 1
                continue

            quote = spec.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                conf = float(spec.get("confidence") or 0.0)
                field_confidences[field_name] = min(conf, _UNVERIFIED_CAP)
                payload[field_name] = value
                evidence_spans[field_name] = {
                    "start": 0,
                    "end": 0,
                    "page": spec.get("page") if spec.get("page") is not None else default_page,
                    "quote_sha256": quote_sha256(quote or ""),
                    "verified": False,
                }
                continue

            match: SpanMatch | None = verify_quote(
                quote,
                source_text,
                page_offsets=page_offsets,
                tolerant=tolerant_quotes,
            )
            verified = match is not None and check_value_in_quote(value, quote)
            conf = float(spec.get("confidence") or 0.0)
            if not verified:
                conf = min(conf, _UNVERIFIED_CAP)

            page = spec.get("page")
            if page is None and match is not None:
                page = match.page
            if page is None:
                page = default_page

            span: dict[str, Any] = {
                "start": match.start if match else 0,
                "end": match.end if match else 0,
                "page": page,
                "quote_sha256": quote_sha256(quote),
                "verified": verified,
            }
            if box_for_field:
                box = box_for_field.get((event_type, field_name))
                if box is not None:
                    span["box"] = box

            payload[field_name] = value
            field_confidences[field_name] = conf
            evidence_spans[field_name] = span

        if not payload:
            continue

        try:
            normalised = validate_payload(event_type, payload)
        except PayloadError:
            dropped["payload_validation_failed"] = dropped.get("payload_validation_failed", 0) + 1
            continue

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

    return drafts


__all__ = ["events_to_drafts"]
