"""Merge text and vision extraction drafts; surface cross-modality conflicts."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from secondlook.ingest.drafts import ProposalDraft
from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

MERGED_EXTRACTOR = "merged"


def _variant_short(variant: str) -> str:
    forms = protein_variant_forms(variant)
    return min(forms, key=len).casefold()


def identity_key(
    draft_or_payload: ProposalDraft | dict[str, Any],
    event_type: str | None = None,
) -> tuple[Any, ...]:
    """Stable identity key for an event (draft or payload dict)."""
    if isinstance(draft_or_payload, ProposalDraft):
        payload = draft_or_payload.payload
        et = draft_or_payload.event_type
    else:
        if event_type is None:
            raise TypeError("event_type required when draft_or_payload is a dict")
        payload = draft_or_payload
        et = event_type
    if et == "ALTERATION_OBSERVED":
        return (
            et,
            normalize_gene(str(payload.get("gene", ""))),
            _variant_short(str(payload.get("variant", ""))),
        )
    if et == "BIOMARKER_MEASURED":
        return (et, str(payload.get("name", "")).casefold())
    if et == "LAB_RESULT":
        return (et, str(payload.get("analyte", "")).casefold(), payload.get("measured_on") or "")
    if et == "PERFORMANCE_STATUS":
        return (et, str(payload.get("scale", "")).casefold(), payload.get("assessed_on") or "")
    if et == "TREATMENT_LINE":
        return (
            et,
            str(payload.get("regimen", "")).casefold(),
            str(payload.get("action", "")).casefold(),
        )
    if et == "DISEASE_ASSESSMENT":
        return (et, payload.get("assessed_on") or "")
    if et == "COMORBIDITY":
        return (et, str(payload.get("condition", "")).casefold())
    if et == "CLINICAL_QUESTION":
        return (et, str(payload.get("text", "")).casefold())
    return (et,)


def field_values_equal(a: object, b: object) -> bool:
    if a == b:
        return True
    try:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return float(a) == float(b)
    except (TypeError, ValueError):
        pass
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return False


def _merge_agreeing(a: ProposalDraft, b: ProposalDraft) -> ProposalDraft:
    field_confidences: dict[str, float] = {}
    evidence_spans: dict[str, dict[str, Any]] = {}

    keys = set(a.field_confidences) | set(b.field_confidences)
    for name in keys:
        ca = a.field_confidences.get(name, 0.0)
        cb = b.field_confidences.get(name, 0.0)
        field_confidences[name] = min(1.0, max(ca, cb) + 0.1)

        span_a = a.evidence_spans.get(name, {})
        span_b = b.evidence_spans.get(name, {})
        verified = bool(span_a.get("verified")) or bool(span_b.get("verified"))
        merged_span = dict(span_a) if span_a.get("verified") else dict(span_b)
        if not span_a.get("verified") and span_b:
            merged_span.update({k: v for k, v in span_b.items() if k not in merged_span})
        if "box" in span_b and "box" not in span_a:
            merged_span["box"] = span_b["box"]
        merged_span["verified"] = verified
        evidence_spans[name] = merged_span

    return ProposalDraft(
        event_type=a.event_type,
        payload=dict(a.payload),
        field_confidences=field_confidences,
        evidence_spans=evidence_spans,
        extractor=MERGED_EXTRACTOR,
        generator_version=a.generator_version,
        occurred_at=a.occurred_at or b.occurred_at,
        conflict=None,
    )


def _conflict_fields(a: ProposalDraft, b: ProposalDraft) -> list[str]:
    fields: list[str] = []
    for key in set(a.payload) | set(b.payload):
        if not field_values_equal(a.payload.get(key), b.payload.get(key)):
            fields.append(key)
    return sorted(fields)


def merge(
    text_drafts: list[ProposalDraft],
    vision_drafts: list[ProposalDraft],
) -> list[ProposalDraft]:
    """Merge drafts from text and vision extractors."""
    remaining_text = list(text_drafts)
    remaining_vision = list(vision_drafts)
    out: list[ProposalDraft] = []
    used_text: set[int] = set()
    used_vision: set[int] = set()

    for ti, td in enumerate(remaining_text):
        if ti in used_text:
            continue
        key = identity_key(td)
        match_vi: int | None = None
        for vi, vd in enumerate(remaining_vision):
            if vi in used_vision:
                continue
            if identity_key(vd) == key:
                match_vi = vi
                break

        if match_vi is None:
            out.append(td)
            used_text.add(ti)
            continue

        vd = remaining_vision[match_vi]
        differing = _conflict_fields(td, vd)
        if differing:
            idx_a = len(out)
            out.append(
                replace(
                    td,
                    conflict={"with": [f"draft:{idx_a + 1}"], "fields": differing},
                )
            )
            out.append(
                replace(
                    vd,
                    conflict={"with": [f"draft:{idx_a}"], "fields": differing},
                )
            )
        else:
            out.append(_merge_agreeing(td, vd))

        used_text.add(ti)
        used_vision.add(match_vi)

    for vi, vd in enumerate(remaining_vision):
        if vi not in used_vision:
            out.append(vd)

    return out


__all__ = ["MERGED_EXTRACTOR", "field_values_equal", "identity_key", "merge"]
