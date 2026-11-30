"""Helpers for assembling agent prompts."""

from __future__ import annotations

import json
from collections.abc import Sequence

from secondlook.llm.prompts import get_prompt
from secondlook.llm.types import ToolSpec


def render_tool_catalog(specs: Sequence[ToolSpec]) -> str:
    lines: list[str] = []
    for spec in specs:
        lines.append(f"- {spec.name}: {spec.description}")
        lines.append(f"  parameters: {json.dumps(spec.parameters, sort_keys=True)}")
    return "\n".join(lines)


def prompted_protocol_text(specs: Sequence[ToolSpec]) -> str:
    template = get_prompt("agent.prompted_protocol").text
    return template.replace("{tool_catalog}", render_tool_catalog(specs))
