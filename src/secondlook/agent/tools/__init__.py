"""Agent-facing read-only tools over evidence and case data."""

from __future__ import annotations

from collections.abc import Sequence

from secondlook.agent.tools.access_pathways import ACCESS_PATHWAYS
from secondlook.agent.tools.base import Tool, ToolContext, ToolResult, execute
from secondlook.agent.tools.case_timeline import CASE_TIMELINE
from secondlook.agent.tools.evidence_search import EVIDENCE_SEARCH
from secondlook.agent.tools.literature_search import LITERATURE_SEARCH
from secondlook.agent.tools.trial_match import TRIAL_MATCH
from secondlook.agent.tools.trial_search import TRIAL_SEARCH
from secondlook.llm.types import ToolSpec

_ALL_TOOLS: tuple[Tool, ...] = (
    EVIDENCE_SEARCH,
    TRIAL_SEARCH,
    LITERATURE_SEARCH,
    ACCESS_PATHWAYS,
    CASE_TIMELINE,
    TRIAL_MATCH,
)

_BY_NAME: dict[str, Tool] = {tool.name: tool for tool in _ALL_TOOLS}


def default_tools() -> list[Tool]:
    return list(_ALL_TOOLS)


def tool_by_name(name: str) -> Tool | None:
    return _BY_NAME.get(name)


def specs(tools: Sequence[Tool] | None = None) -> list[ToolSpec]:
    chosen = tools if tools is not None else _ALL_TOOLS
    return [tool.spec() for tool in chosen]


__all__ = [
    "Tool",
    "ToolContext",
    "ToolResult",
    "default_tools",
    "execute",
    "specs",
    "tool_by_name",
]
