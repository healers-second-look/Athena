"""Shared stubs for offline agent loop tests."""

from __future__ import annotations

from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult


def stub_evidence_tool(
    *,
    name: str = "evidence_search",
    source_id: str = "test:ev-1",
    with_error: bool = False,
) -> Tool:
    def _fn(_ctx: ToolContext, _args: dict[str, Any]) -> ToolResult:
        if with_error:
            return ToolResult(content={}, error="graph down")
        item = {
            "source_id": source_id,
            "summary": "EGFR T790M confers resistance.",
            "gene": "EGFR",
            "variant": "T790M",
            "level": "A",
            "citation_url": "http://civicdb.org/links/evidence_items/1",
        }
        return ToolResult(content={"items": [item]}, source_ids=(source_id,))

    return Tool(
        name=name,
        description="Stub evidence search for tests.",
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": {"genes": {"type": "array", "items": {"type": "string"}}},
        },
        fn=_fn,
    )
