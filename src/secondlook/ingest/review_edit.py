"""Interpret clinician review instructions into a validated, deterministic plan."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from secondlook.api.schemas import (
    InterpretationDrop,
    InterpretationPlan,
    PlanAcceptItem,
    PlanEditItem,
    PlanNewProposal,
    PlanRejectItem,
)
from secondlook.case.models import EVENT_TYPES, ProposedEvent
from secondlook.case.payloads import PayloadError, validate_payload
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.reconcile import normalise_draft
from secondlook.llm.base import ChatModel
from secondlook.llm.prompts import get_prompt
from secondlook.llm.types import GenerationParams, Message, ModelResponse

_NUMBER_WORDS: dict[str, float] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}

_HER2_IHC = re.compile(r"^(?:ihc\s*)?([0-3])(\+)?$", re.I)

ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "ALTERATION_OBSERVED": frozenset(
        {"gene", "variant", "variant_type", "assay", "tested_on", "origin", "vaf"}
    ),
    "BIOMARKER_MEASURED": frozenset({"name", "value", "unit", "measured_on"}),
    "TREATMENT_LINE": frozenset({"regimen", "action", "line", "reason"}),
    "DISEASE_ASSESSMENT": frozenset(
        {"status", "sites", "assessed_on", "modality", "recist", "lesion_sites"}
    ),
    "CLINICAL_QUESTION": frozenset({"text"}),
    "PERFORMANCE_STATUS": frozenset({"scale", "value", "assessed_on"}),
    "LAB_RESULT": frozenset(
        {
            "analyte",
            "value",
            "unit",
            "reference_low",
            "reference_high",
            "flag",
            "measured_on",
            "panel",
        }
    ),
    "COMORBIDITY": frozenset({"condition", "status", "severity", "noted_on"}),
}

REVIEW_EDIT_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "edits": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "proposal_id": {"type": "string"},
                    "field": {"type": "string"},
                    "new_value": {},
                    "unit": {"type": ["string", "null"]},
                },
                "required": ["proposal_id", "field", "new_value"],
            },
        },
        "accept": {"type": "array", "items": {"type": "string"}},
        "reject": {"type": "array", "items": {"type": "string"}},
        "new": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "event_type": {"type": "string"},
                    "fields": {"type": "object"},
                },
                "required": ["event_type", "fields"],
            },
        },
        "unclear": {"type": ["string", "null"]},
    },
    "required": ["edits", "accept", "reject", "new", "unclear"],
    "additionalProperties": False,
}


def allowed_fields(event_type: str) -> frozenset[str]:
    return ALLOWED_FIELDS.get(event_type, frozenset())


def plan_token_for(proposals: list[ProposedEvent]) -> str:
    parts: list[str] = []
    for p in sorted(proposals, key=lambda row: str(row.id)):
        blob = json.dumps(
            {"id": str(p.id), "status": p.status, "payload": p.payload},
            sort_keys=True,
            separators=(",", ":"),
        )
        parts.append(blob)
    digest = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    return digest


def _parse_number_word(text: str) -> float | None:
    tokens = re.findall(r"[a-z]+", text.casefold())
    if not tokens:
        return None
    total = 0.0
    current = 0.0
    for tok in tokens:
        if tok not in _NUMBER_WORDS:
            return None
        val = _NUMBER_WORDS[tok]
        if val == 100:
            current = max(current, 1.0) * 100
        else:
            current += val
    total += current
    return total


def _coerce_scalar(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        # "2.0" said for a score is the integer 2; keep real decimals as floats.
        return int(value) if value.is_integer() else value
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped:
        return value
    if re.fullmatch(r"-?\d+(?:\.\d+)?", stripped):
        return float(stripped) if "." in stripped else int(stripped)
    words = _parse_number_word(stripped)
    if words is not None:
        return int(words) if words == int(words) else words
    return stripped


def _normalise_her2_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    m = _HER2_IHC.match(text.replace(" ", ""))
    if not m:
        return value
    base = m.group(1)
    plus = m.group(2)
    if base == "0":
        return "0"
    return f"{base}{plus or '+'}"


def normalise_edit_value(event_type: str, field: str, value: Any, payload: dict[str, Any]) -> Any:
    coerced = _coerce_scalar(value)
    draft = ProposalDraft(
        event_type=event_type,
        payload={**payload, field: coerced},
        field_confidences={field: 1.0},
        evidence_spans={field: {"verified": True}},
        extractor="doctor_entered",
        generator_version="review_edit/1",
    )
    normed = normalise_draft(draft)
    out = normed.payload.get(field, coerced)
    if event_type == "BIOMARKER_MEASURED" and str(payload.get("name", "")).upper() == "HER2":
        if field == "value":
            out = _normalise_her2_value(out)
    return out


def _strip_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def parse_review_edit_payload(raw: str | Any) -> dict[str, Any] | None:
    data: Any
    if isinstance(raw, dict):
        data = raw
    else:
        if not isinstance(raw, str):
            return None
        try:
            data = json.loads(_strip_fence(raw))
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    for key in ("edits", "accept", "reject", "new"):
        if key not in data:
            return None
    return data


def build_proposal_context(proposals: list[ProposedEvent]) -> str:
    rows: list[dict[str, Any]] = []
    for p in proposals:
        rows.append(
            {
                "id": str(p.id),
                "event_type": p.event_type,
                "payload": p.payload,
                "allowed_fields": sorted(allowed_fields(p.event_type)),
            }
        )
    return json.dumps(rows, separators=(",", ":"), sort_keys=True)


def call_review_edit_model(
    model: ChatModel,
    *,
    instruction: str,
    proposals: list[ProposedEvent],
) -> tuple[dict[str, Any] | None, list[ModelResponse]]:
    prompt = get_prompt("ingest.review_edit")
    params: GenerationParams | None = None
    if model.capabilities.json_schema:
        params = GenerationParams(response_schema=REVIEW_EDIT_RESPONSE_SCHEMA)
    context = build_proposal_context(proposals)
    user = json.dumps(
        {"instruction": instruction, "proposals": json.loads(context)},
        separators=(",", ":"),
    )
    messages = [Message.system(prompt.text), Message.user(user)]
    responses: list[ModelResponse] = []
    response = model.generate(messages, params=params)
    responses.append(response)
    parsed = None
    if response.parsed_json:
        parsed = parse_review_edit_payload(response.parsed_json)
    if parsed is None:
        parsed = parse_review_edit_payload(response.text)
    if parsed is not None:
        return parsed, responses
    repair = get_prompt("ingest.review_edit.repair")
    repair_messages = [
        Message.system(repair.text),
        Message.user("The previous output was not valid review_edit JSON."),
    ]
    repaired = model.generate(repair_messages, params=params)
    responses.append(repaired)
    if repaired.parsed_json:
        parsed = parse_review_edit_payload(repaired.parsed_json)
    if parsed is None:
        parsed = parse_review_edit_payload(repaired.text)
    return parsed, responses


def _field_allowed(proposal: ProposedEvent, field: str) -> bool:
    return field in allowed_fields(proposal.event_type)


def detect_raw_safety_violations(
    raw: dict[str, Any],
    proposals_by_id: dict[str, ProposedEvent],
) -> list[InterpretationDrop]:
    view_ids = frozenset(proposals_by_id)
    drops: list[InterpretationDrop] = []
    for item in raw.get("edits") or []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("proposal_id", ""))
        field = str(item.get("field", ""))
        if pid not in view_ids:
            drops.append(
                InterpretationDrop(
                    kind="safety",
                    detail=f"edit:{pid}:{field}",
                    reason="proposal_id_outside_view",
                )
            )
        elif pid in view_ids and field and not _field_allowed(proposals_by_id[pid], field):
            drops.append(
                InterpretationDrop(
                    kind="safety",
                    detail=f"edit:{pid}:{field}",
                    reason="field_not_allowed",
                )
            )
    for token in raw.get("accept") or []:
        tid = str(token)
        if tid not in view_ids:
            drops.append(
                InterpretationDrop(
                    kind="safety", detail=f"accept:{tid}", reason="proposal_id_outside_view"
                )
            )
    for token in raw.get("reject") or []:
        tid = str(token)
        if tid not in view_ids:
            drops.append(
                InterpretationDrop(
                    kind="safety", detail=f"reject:{tid}", reason="proposal_id_outside_view"
                )
            )
    return drops


def validate_interpretation(
    raw: dict[str, Any],
    proposals: list[ProposedEvent],
) -> InterpretationPlan:
    by_id = {str(p.id): p for p in proposals}
    drops: list[InterpretationDrop] = []
    edits_out: list[PlanEditItem] = []
    accept_out: list[PlanAcceptItem] = []
    reject_out: list[PlanRejectItem] = []
    new_out: list[PlanNewProposal] = []
    unclear = raw.get("unclear")
    if unclear is not None:
        unclear = str(unclear).strip() or None

    for item in raw.get("edits") or []:
        if not isinstance(item, dict):
            drops.append(InterpretationDrop(kind="edit", detail="?", reason="malformed_edit"))
            continue
        pid = str(item.get("proposal_id", ""))
        field = str(item.get("field", ""))
        proposal = by_id.get(pid)
        if proposal is None:
            drops.append(
                InterpretationDrop(kind="edit", detail=f"{pid}:{field}", reason="unknown_proposal")
            )
            continue
        if not _field_allowed(proposal, field):
            drops.append(
                InterpretationDrop(kind="edit", detail=f"{pid}:{field}", reason="field_not_allowed")
            )
            continue
        new_value = item.get("new_value")
        merged = dict(proposal.payload)
        if item.get("unit") and proposal.event_type == "LAB_RESULT":
            merged["unit"] = item.get("unit")
        normalised = normalise_edit_value(proposal.event_type, field, new_value, merged)
        merged[field] = normalised
        try:
            validate_payload(proposal.event_type, merged)
        except PayloadError as exc:
            drops.append(
                InterpretationDrop(
                    kind="edit",
                    detail=f"{pid}:{field}",
                    reason=f"payload_invalid:{exc}",
                )
            )
            continue
        before = proposal.payload.get(field)
        if before == normalised:
            continue
        edits_out.append(
            PlanEditItem(
                proposal_id=pid,
                field=field,
                before=before,
                after=normalised,
            )
        )

    for token in raw.get("accept") or []:
        pid = str(token)
        if pid not in by_id:
            drops.append(InterpretationDrop(kind="accept", detail=pid, reason="unknown_proposal"))
            continue
        accept_out.append(PlanAcceptItem(proposal_id=pid))

    for token in raw.get("reject") or []:
        pid = str(token)
        if pid not in by_id:
            drops.append(InterpretationDrop(kind="reject", detail=pid, reason="unknown_proposal"))
            continue
        reject_out.append(PlanRejectItem(proposal_id=pid))

    for item in raw.get("new") or []:
        if not isinstance(item, dict):
            drops.append(InterpretationDrop(kind="new", detail="?", reason="malformed_new"))
            continue
        event_type = str(item.get("event_type", ""))
        if event_type not in EVENT_TYPES:
            drops.append(
                InterpretationDrop(kind="new", detail=event_type, reason="unknown_event_type")
            )
            continue
        fields = item.get("fields")
        if not isinstance(fields, dict):
            drops.append(
                InterpretationDrop(kind="new", detail=event_type, reason="fields_not_object")
            )
            continue
        extra = set(fields) - allowed_fields(event_type)
        if extra:
            drops.append(
                InterpretationDrop(
                    kind="new",
                    detail=event_type,
                    reason=f"fields_not_allowed:{','.join(sorted(extra))}",
                )
            )
            continue
        draft = ProposalDraft(
            event_type=event_type,
            payload=dict(fields),
            field_confidences={k: 1.0 for k in fields},
            evidence_spans={k: {"verified": True} for k in fields},
            extractor="doctor_entered",
            generator_version="review_edit/1",
        )
        normed = normalise_draft(draft)
        try:
            validated = validate_payload(event_type, normed.payload)
        except PayloadError as exc:
            drops.append(
                InterpretationDrop(
                    kind="new",
                    detail=event_type,
                    reason=f"payload_invalid:{exc}",
                )
            )
            continue
        new_out.append(
            PlanNewProposal(event_type=event_type, fields=validated, before=None, after=validated)
        )

    token = plan_token_for(proposals)
    return InterpretationPlan(
        plan_token=token,
        proposal_ids=sorted(by_id),
        edits=edits_out,
        accept=accept_out,
        reject=reject_out,
        new=new_out,
        unclear=unclear,
        drops=drops,
    )


def plan_stale(plan: InterpretationPlan, proposals: list[ProposedEvent]) -> bool:
    return plan.plan_token != plan_token_for(proposals)


def new_proposal_model(
    case_id: uuid.UUID,
    document_id: uuid.UUID,
    item: PlanNewProposal,
) -> ProposedEvent:
    from datetime import UTC, datetime

    return ProposedEvent(
        id=uuid.uuid4(),
        case_id=case_id,
        document_id=document_id,
        event_type=item.event_type,
        payload=dict(item.fields),
        field_confidences={k: 1.0 for k in item.fields},
        evidence_spans={k: {"verified": True} for k in item.fields},
        extractor="doctor_entered",
        generator_version="review_edit/1",
        status="pending",
        occurred_on=item.fields.get("measured_on")
        or item.fields.get("assessed_on")
        or item.fields.get("tested_on")
        or item.fields.get("noted_on"),
        conflict=None,
        created_at=datetime.now(UTC),
    )


__all__ = [
    "ALLOWED_FIELDS",
    "allowed_fields",
    "build_proposal_context",
    "call_review_edit_model",
    "detect_raw_safety_violations",
    "new_proposal_model",
    "normalise_edit_value",
    "plan_stale",
    "plan_token_for",
    "parse_review_edit_payload",
    "validate_interpretation",
]
