"""Semantic literature search over indexed publication text."""

from __future__ import annotations

from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult, truncate_text
from secondlook.retrieval import RetrievalQuery, retrieve


def _literature_search(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    k = int(args.get("k", 8))
    query = RetrievalQuery(free_text=args["query"], k=k, include_trials=False)
    if ctx.graph is None:
        from secondlook.retrieval.graph_port import connect_default_graph

        graph = connect_default_graph()
    else:
        graph = ctx.graph
    result = retrieve(query, graph=graph)
    if "semantic" in result.skipped:
        content = {
            "items": [],
            "unavailable_reason": result.skipped["semantic"],
            "skipped": result.skipped,
        }
        return ToolResult(content=content, source_ids=())

    items = []
    for ev in result.evidence:
        if ev.kind != "publication":
            continue
        items.append(
            {
                "source_id": ev.source_id,
                "title": ev.title,
                "summary": truncate_text(ev.text, limit=400),
                "citation_url": ev.citation_url,
            }
        )
    content = {"items": items, "skipped": result.skipped}
    source_ids = tuple(row["source_id"] for row in items)
    return ToolResult(content=content, source_ids=source_ids)


LITERATURE_SEARCH = Tool(
    name="literature_search",
    description=(
        "Search indexed publication text with free-text queries when the semantic "
        "index is available; otherwise reports why search is unavailable."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "required": ["query"],
        "properties": {
            "query": {"type": "string", "maxLength": 300},
            "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
        },
    },
    fn=_literature_search,
)
