"""Match recruiting trials to a case using rule-based criteria extraction."""

from __future__ import annotations

import uuid
from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult
from secondlook.query.trial_access import match_trials_for_case
from secondlook.retrieval.evidence_build import trial_source_id


def _short_reasons(item) -> list[str]:
    parts: list[str] = []
    for label, values in (
        ("matched", item.matched_criteria),
        ("unresolved", item.unresolved_criteria),
        ("violated", item.violated_criteria),
    ):
        for value in values:
            parts.append(f"{label}: {value}"[:120])
            if len(parts) >= 5:
                return parts
    return parts[:5]


def _trial_match(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    if ctx.case_store is None:
        return ToolResult(content={}, error="no case store configured")
    case_id = uuid.UUID(args["case_id"])
    if ctx.case_store.get_case(case_id) is None:
        return ToolResult(content={}, error=f"unknown case {case_id}")
    result = match_trials_for_case(
        ctx.case_store,
        case_id,
        graph=ctx.graph,
    )
    items = []
    for match in result.items:
        source_id = trial_source_id(match.trial_id)
        items.append(
            {
                "source_id": source_id,
                "bucket": match.bucket,
                "reasons": _short_reasons(match),
            }
        )
    content = {"items": items, "empty_reason": result.empty_reason}
    source_ids = tuple(row["source_id"] for row in items)
    return ToolResult(content=content, source_ids=source_ids)


TRIAL_MATCH = Tool(
    name="trial_match",
    description=(
        "Run trial matching for a case: candidate lookup, criteria extraction, and "
        "bucketed results with brief match reasons."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id"],
        "properties": {
            "case_id": {"type": "string", "maxLength": 64},
        },
    },
    fn=_trial_match,
)
