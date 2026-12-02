"""Deterministic normalisation and reconciliation against the case event log."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from secondlook.case.models import CaseEvent, ProposedEvent
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.merge import field_values_equal, identity_key
from secondlook.ingest.structured.labs import (
    _apply_unit_conversion,
    _build_analyte_index,
    _normalise_date,
)
from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "ingest" / "drugs.yaml"

_BIOMARKER_CANONICAL: dict[str, str] = {
    "er": "ER",
    "er status": "ER",
    "estrogen receptor": "ER",
    "pr": "PR",
    "pr status": "PR",
    "progesterone receptor": "PR",
    "her2": "HER2",
    "her-2": "HER2",
    "erbb2": "HER2",
    "ki-67": "Ki-67",
    "ki67": "Ki-67",
    "pd-l1": "PD-L1",
    "pdl1": "PD-L1",
    "tmb": "TMB",
    "msi": "MSI",
}

_REGIMEN_SPLIT = re.compile(r"\s*(?:\+|/|\band\b)\s*", re.I)


def _load_drug_index() -> tuple[dict[str, str], frozenset[str]]:
    with _CONFIG_PATH.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    acronyms = frozenset(str(a).upper() for a in raw.get("regimen_acronyms", []))
    by_alias: dict[str, str] = {}
    for entry in raw.get("drugs", []):
        canonical = str(entry["canonical"]).strip().lower()
        by_alias[canonical] = canonical
        for alias in entry.get("aliases", []):
            by_alias[str(alias).strip().lower()] = canonical
    return by_alias, acronyms


_DRUG_INDEX, _REGIMEN_ACRONYMS = _load_drug_index()


def _variant_canonical(variant: str) -> str:
    forms = protein_variant_forms(variant)
    return min(forms, key=len)


def _normalise_drug_token(token: str) -> str:
    cleaned = token.strip()
    if not cleaned:
        return cleaned
    upper = cleaned.upper()
    if upper in _REGIMEN_ACRONYMS:
        return upper
    return _DRUG_INDEX.get(cleaned.lower(), cleaned.lower())


def normalise_regimen(regimen: str) -> str:
    """Map brands to generics; split combination regimens and sort components."""
    if not regimen.strip():
        return regimen
    parts = [p.strip() for p in _REGIMEN_SPLIT.split(regimen) if p.strip()]
    if not parts:
        return regimen.strip()
    if len(parts) == 1 and parts[0].upper() in _REGIMEN_ACRONYMS:
        return parts[0].upper()
    normalised = sorted({_normalise_drug_token(p) for p in parts})
    return " + ".join(normalised)


def _normalise_biomarker_name(name: str) -> str:
    key = name.strip().casefold()
    return _BIOMARKER_CANONICAL.get(key, name.strip())


def _normalise_lab_payload(
    payload: dict[str, Any], analyte_index: dict[str, dict]
) -> dict[str, Any]:
    out = dict(payload)
    raw_analyte = str(payload.get("analyte", ""))
    meta = analyte_index.get(raw_analyte.strip().casefold())
    if meta:
        out["analyte"] = meta["canonical"]
        value = payload.get("value")
        if isinstance(value, (int, float)):
            converted, unit = _apply_unit_conversion(float(value), payload.get("unit"), meta)
            out["value"] = converted
            if unit:
                out["unit"] = unit
    measured = out.get("measured_on")
    if isinstance(measured, str):
        iso = _normalise_date(measured)
        if iso:
            out["measured_on"] = iso
    return out


_IHC_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3"}
_IHC_SCORE = re.compile(
    r"^(?:ihc\s*)?(?:score\s*)?([0-3]|zero|one|two|three)\s*(\+|plus)?(?:\s*\(.*\))?$", re.I
)
_IHC_BIOMARKERS = frozenset({"HER2"})


def normalise_ihc_score(value: Any) -> Any:
    """HER2-style IHC scores to one form: "0", "1+", "2+", "3+". Accepts spoken
    and typed variants ("two plus", "2 +", "IHC 3+", "1+ (equivocal)");
    anything else is returned unchanged."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and 0 <= value <= 3:
        value = str(value)
    if not isinstance(value, str):
        return value
    m = _IHC_SCORE.match(value.strip())
    if not m:
        return value
    digit = _IHC_WORDS.get(m.group(1).lower(), m.group(1))
    return "0" if digit == "0" else f"{digit}+"


def normalise_draft(draft: ProposalDraft) -> ProposalDraft:
    """Return a copy with normalised genes, variants, drugs, units, biomarkers, and dates."""
    payload = dict(draft.payload)
    et = draft.event_type
    analyte_index, _, _ = _build_analyte_index()

    if et == "ALTERATION_OBSERVED":
        if "gene" in payload:
            payload["gene"] = normalize_gene(str(payload["gene"]))
        if "variant" in payload:
            payload["variant"] = _variant_canonical(str(payload["variant"]))
    elif et == "TREATMENT_LINE" and "regimen" in payload:
        payload["regimen"] = normalise_regimen(str(payload["regimen"]))
        if "action" in payload:
            payload["action"] = str(payload["action"]).strip().lower()
    elif et == "BIOMARKER_MEASURED":
        if "name" in payload:
            payload["name"] = _normalise_biomarker_name(str(payload["name"]))
        if payload.get("name") in _IHC_BIOMARKERS and "value" in payload:
            payload["value"] = normalise_ihc_score(payload["value"])
        measured = payload.get("measured_on")
        if isinstance(measured, str):
            iso = _normalise_date(measured)
            if iso:
                payload["measured_on"] = iso
    elif et == "LAB_RESULT":
        payload = _normalise_lab_payload(payload, analyte_index)
    elif et == "PERFORMANCE_STATUS":
        if "scale" in payload:
            payload["scale"] = str(payload["scale"]).strip().upper()
        assessed = payload.get("assessed_on")
        if isinstance(assessed, str):
            iso = _normalise_date(assessed)
            if iso:
                payload["assessed_on"] = iso
    elif et == "DISEASE_ASSESSMENT":
        assessed = payload.get("assessed_on")
        if isinstance(assessed, str):
            iso = _normalise_date(assessed)
            if iso:
                payload["assessed_on"] = iso

    occurred = draft.occurred_at
    if occurred:
        iso = _normalise_date(occurred)
        if iso:
            occurred = iso

    return replace(draft, payload=payload, occurred_at=occurred)


def _payloads_match(a: dict[str, Any], b: dict[str, Any]) -> bool:
    keys = set(a) | set(b)
    return all(field_values_equal(a.get(k), b.get(k)) for k in keys)


#: Fields that describe how a fact was measured rather than the fact itself
#: ("NGS" vs "NGS (VCF)"). A difference in these alone is not a disagreement.
_DESCRIPTIVE_FIELDS = frozenset({"assay"})


def _has_value(value: Any) -> bool:
    return value not in (None, "", [], {})


def _covers(other: dict[str, Any], draft: dict[str, Any]) -> bool:
    """True when every value the draft states is already stated the same way in `other`."""
    return all(
        field_values_equal(value, other.get(key))
        for key, value in draft.items()
        if _has_value(value) and key not in _DESCRIPTIVE_FIELDS
    )


def _specific_conflict(
    a: ProposalDraft, b_payload: dict[str, Any], b_type: str
) -> list[str] | None:
    """Return conflicting field names for known clinical disagreement rules."""
    if a.event_type != b_type:
        return None
    if a.event_type == "PERFORMANCE_STATUS":
        scale_a = str(a.payload.get("scale", "")).upper()
        if scale_a != "ECOG":
            return None
        date_a = a.payload.get("assessed_on") or ""
        date_b = b_payload.get("assessed_on") or ""
        if date_a and date_b and date_a != date_b:
            return None
        if not field_values_equal(a.payload.get("value"), b_payload.get("value")):
            return sorted({"value"})
    if a.event_type == "BIOMARKER_MEASURED":
        name_a = str(a.payload.get("name", "")).upper()
        if name_a != "HER2":
            return None
        date_a = a.payload.get("measured_on")
        date_b = b_payload.get("measured_on")
        if date_a and date_b and date_a != date_b:
            return None
        if not field_values_equal(a.payload.get("value"), b_payload.get("value")):
            return sorted({"value"})
    if a.event_type == "LAB_RESULT":
        if not field_values_equal(a.payload.get("analyte"), b_payload.get("analyte")):
            return None
        date_a = a.payload.get("measured_on") or ""
        date_b = b_payload.get("measured_on") or ""
        if date_a != date_b:
            return None
        if not field_values_equal(a.payload.get("value"), b_payload.get("value")):
            return sorted({"value"})
    return None


def _merge_conflict(
    existing: dict[str, Any] | None,
    *,
    with_ref: str,
    fields: list[str],
) -> dict[str, Any]:
    base = dict(existing) if existing else {"with": [], "fields": []}
    with_list = list(base.get("with", []))
    if with_ref not in with_list:
        with_list.append(with_ref)
    field_set = set(base.get("fields", []))
    field_set.update(fields)
    return {"with": sorted(with_list), "fields": sorted(field_set)}


@dataclass(frozen=True)
class ReconciledDraft:
    """One draft after normalisation with intake status metadata."""

    draft: ProposalDraft
    status: str
    duplicate_of: str | None = None


@dataclass(frozen=True)
class ReconcileResult:
    """Output of reconcile: normalised drafts with duplicate/conflict status."""

    drafts: tuple[ReconciledDraft, ...]
    duplicate_count: int = 0
    conflict_count: int = 0


def reconcile(
    drafts: list[ProposalDraft],
    *,
    existing_events: list[CaseEvent],
    pending_proposals: list[ProposedEvent],
) -> ReconcileResult:
    """Normalise drafts, collapse within-batch duplicates, and flag conflicts."""
    normalised = [normalise_draft(d) for d in drafts]

    # Within-batch collapse: identical key + payload, or one draft only restating
    # part of another (e.g. the narrative and the coded entry of one FHIR export).
    # The fuller draft is kept.
    batch_kept: list[ProposalDraft] = []
    for draft in normalised:
        key = identity_key(draft)
        duplicate_in_batch = False
        for i, kept in enumerate(batch_kept):
            if identity_key(kept) != key:
                continue
            if _payloads_match(kept.payload, draft.payload) or _covers(kept.payload, draft.payload):
                duplicate_in_batch = True
                break
            if _covers(draft.payload, kept.payload):
                batch_kept[i] = draft
                duplicate_in_batch = True
                break
        if not duplicate_in_batch:
            batch_kept.append(draft)

    # Several events/proposals can share an identity key (e.g. HER2 reported
    # as 1+ by one source and 3+ by another), so keep all of them per key.
    events_by_key: dict[tuple[Any, ...], list[CaseEvent]] = {}
    for event in existing_events:
        events_by_key.setdefault(identity_key(event.payload, event.event_type), []).append(event)

    proposals_by_key: dict[tuple[Any, ...], list[ProposedEvent]] = {}
    for proposal in pending_proposals:
        proposals_by_key.setdefault(identity_key(proposal.payload, proposal.event_type), []).append(
            proposal
        )

    out: list[ReconciledDraft] = []
    dup_count = 0
    conflict_count = 0

    def _conflict_fields(draft: ProposalDraft, other_payload: dict, other_type: str):
        fields = _specific_conflict(draft, other_payload, other_type)
        if fields is None and not _payloads_match(draft.payload, other_payload):
            # A field one source leaves out is not a disagreement: only values
            # both sources state, and state differently, count as a conflict.
            fields = sorted(
                k
                for k in set(draft.payload) | set(other_payload)
                if k not in _DESCRIPTIVE_FIELDS
                and _has_value(draft.payload.get(k))
                and _has_value(other_payload.get(k))
                and not field_values_equal(draft.payload.get(k), other_payload.get(k))
            )
        return fields

    for draft in batch_kept:
        key = identity_key(draft)
        status = "pending"
        duplicate_of: str | None = None
        conflict = draft.conflict
        payload = draft.payload
        same_events = events_by_key.get(key, [])
        same_proposals = proposals_by_key.get(key, [])

        # An exact match anywhere wins: the fact is already known, so it is a
        # duplicate even if another source disagrees (that disagreement is
        # already flagged on the existing proposal).
        identical_event = next(
            (e for e in same_events if _payloads_match(payload, e.payload)), None
        )
        identical_prop = next(
            (p for p in same_proposals if _payloads_match(payload, p.payload)), None
        )
        # A draft that only restates part of a known fact (e.g. the same diagnosis
        # without its date) adds nothing: treat it as a duplicate, not a conflict.
        if identical_event is None and identical_prop is None:
            identical_event = next(
                (
                    e
                    for e in same_events
                    if _covers(e.payload, payload)
                    and not _specific_conflict(draft, e.payload, e.event_type)
                ),
                None,
            )
            if identical_event is None:
                identical_prop = next(
                    (
                        p
                        for p in same_proposals
                        if _covers(p.payload, payload)
                        and not _specific_conflict(draft, p.payload, p.event_type)
                    ),
                    None,
                )
        if identical_event is not None:
            status = "duplicate"
            duplicate_of = f"event:{identical_event.id}"
            dup_count += 1
        elif identical_prop is not None:
            status = "duplicate"
            duplicate_of = f"proposal:{identical_prop.id}"
            dup_count += 1
        else:
            for event in same_events:
                fields = _conflict_fields(draft, event.payload, event.event_type)
                if fields:
                    conflict = _merge_conflict(
                        conflict, with_ref=f"event:{event.id}", fields=fields
                    )
                    conflict_count += 1
            for proposal in same_proposals:
                fields = _conflict_fields(draft, proposal.payload, proposal.event_type)
                if fields:
                    conflict = _merge_conflict(
                        conflict, with_ref=f"proposal:{proposal.id}", fields=fields
                    )
                    conflict_count += 1

        final_draft = replace(draft, payload=payload, conflict=conflict)
        out.append(ReconciledDraft(draft=final_draft, status=status, duplicate_of=duplicate_of))

    return ReconcileResult(
        drafts=tuple(out), duplicate_count=dup_count, conflict_count=conflict_count
    )


__all__ = [
    "ReconcileResult",
    "ReconciledDraft",
    "normalise_draft",
    "normalise_ihc_score",
    "normalise_regimen",
    "reconcile",
]
