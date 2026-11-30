"""Search recruiting clinical trials on the knowledge graph."""

from __future__ import annotations

from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult
from secondlook.retrieval import RetrievalQuery, retrieve
from secondlook.retrieval.types import Evidence

_STRING_ARRAY = {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 20}


def _trial_status_phase(evidence: Evidence) -> tuple[str | None, str | None]:
    if not evidence.text:
        return None, None
    parts = [p.strip() for p in evidence.text.split(" | ") if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return None, None


def _trial_search(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    k = int(args.get("k", 8))
    query = RetrievalQuery(
        genes=tuple(args.get("genes") or ()),
        disease=args.get("disease"),
        drugs=tuple(args.get("drugs") or ()),
        k=k,
        include_trials=True,
    )
    if ctx.graph is None:
        from secondlook.retrieval.graph_port import connect_default_graph

        graph = connect_default_graph()
    else:
        graph = ctx.graph
    result = retrieve(query, graph=graph)
    items = []
    for ev in result.evidence:
        if ev.kind != "trial":
            continue
        status, phase = _trial_status_phase(ev)
        row = {
            "source_id": ev.source_id,
            "title": ev.title,
            "url": ev.citation_url,
        }
        if status:
            row["status"] = status
        if phase:
            row["phase"] = phase
        items.append(row)
    content = {
        "items": items,
        "query_expansion": result.query_expansion,
        "skipped": result.skipped,
    }
    source_ids = tuple(row["source_id"] for row in items)
    return ToolResult(content=content, source_ids=source_ids)


TRIAL_SEARCH = Tool(
    name="trial_search",
    description=(
        "Find clinical trials linked to genes, diseases, or drugs. "
        "Returns trial registry ids (nct:…) suitable for citation checks."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "genes": _STRING_ARRAY,
            "disease": {"type": "string", "maxLength": 200},
            "drugs": _STRING_ARRAY,
            "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
        },
    },
    fn=_trial_search,
)
