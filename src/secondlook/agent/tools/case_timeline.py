"""Read a case event timeline and derived clinical state."""

from __future__ import annotations

import uuid
from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult


def _safe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop obviously sensitive keys; keep clinically relevant fields."""
    allowed = {
        "gene",
        "variant",
        "variant_type",
        "assay",
        "tested_on",
        "name",
        "value",
        "unit",
        "measured_on",
        "regimen",
        "line",
        "action",
        "reason",
        "status",
        "sites",
        "assessed_on",
        "text",
        "scale",
        "analyte",
        "reference_low",
        "reference_high",
        "flag",
        "panel",
        "condition",
        "severity",
        "noted_on",
        "modality",
        "recist",
        "lesion_sites",
    }
    return {key: payload[key] for key in payload if key in allowed}


def _case_timeline(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    if ctx.case_store is None:
        return ToolResult(content={}, error="no case store configured")
    case_id = uuid.UUID(args["case_id"])
    case = ctx.case_store.get_case(case_id)
    if case is None:
        return ToolResult(content={}, error=f"unknown case {case_id}")
    events = ctx.case_store.list_events(case_id)
    state = ctx.case_store.derive_state(case_id)
    timeline = []
    for event in events:
        event_id = str(getattr(event, "id", ""))
        source_id = f"case:{case_id}:event:{event_id}"
        timeline.append(
            {
                "source_id": source_id,
                "type": event.event_type,
                "occurred_at": event.occurred_at.isoformat(),
                "payload": _safe_payload(dict(event.payload)),
            }
        )
    derived = {
        "alterations": [{"gene": a.gene, "variant": a.variant} for a in state.alterations],
        "biomarkers": [
            {"name": b.name, "value": b.value, "unit": b.unit} for b in state.biomarkers.values()
        ],
        "treatments": [
            {"regimen": t.regimen, "action": t.action, "line": t.line} for t in state.treatments
        ],
    }
    if state.performance_status is not None:
        derived["performance_status"] = {
            "scale": state.performance_status.scale,
            "value": state.performance_status.value,
        }
    abnormal_labs = [
        {
            "analyte": lab.analyte,
            "value": lab.value,
            "flag": lab.flag,
        }
        for lab in state.labs.values()
        if lab.flag in ("low", "high", "critical")
    ]
    if abnormal_labs:
        derived["abnormal_labs"] = abnormal_labs
    if state.comorbidities:
        derived["comorbidities"] = [c.condition for c in state.comorbidities]
    content = {"events": timeline, "derived_state": derived}
    source_ids = tuple(row["source_id"] for row in timeline)
    return ToolResult(content=content, source_ids=source_ids)


CASE_TIMELINE = Tool(
    name="case_timeline",
    description=(
        "Load ordered case events and a summary of derived alterations, biomarkers, "
        "and treatments. Requires a configured case store."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id"],
        "properties": {
            "case_id": {"type": "string", "maxLength": 64},
        },
    },
    fn=_case_timeline,
)
