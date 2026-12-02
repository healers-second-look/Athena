"""Search curated clinical evidence on the knowledge graph."""

from __future__ import annotations

from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult, truncate_text
from secondlook.retrieval import RetrievalQuery, retrieve

_STRING_ARRAY = {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 20}


def _evidence_search(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    k = int(args.get("k", 8))
    query = RetrievalQuery(
        genes=tuple(args.get("genes") or ()),
        variants=tuple(args.get("variants") or ()),
        disease=args.get("disease"),
        drugs=tuple(args.get("drugs") or ()),
        k=k,
        include_trials=False,
    )
    if ctx.graph is None:
        from secondlook.retrieval.graph_port import connect_default_graph

        graph = connect_default_graph()
    else:
        graph = ctx.graph
    result = retrieve(query, graph=graph)
    items = []
    for ev in result.evidence:
        if ev.kind == "trial":
            continue
        items.append(
            {
                "source_id": ev.source_id,
                "kind": ev.kind,
                "level": ev.evidence_level,
                "gene": ev.gene,
                "variant": ev.variant,
                "disease": ev.disease,
                "drug": ev.drug,
                "summary": truncate_text(ev.text, limit=400),
                "citation_url": ev.citation_url,
            }
        )
    content = {
        "items": items,
        "query_expansion": result.query_expansion,
        "skipped": result.skipped,
    }
    source_ids = tuple(row["source_id"] for row in items)
    return ToolResult(content=content, source_ids=source_ids)


EVIDENCE_SEARCH = Tool(
    name="evidence_search",
    description=(
        "Find CIViC and related curated evidence for genes, variants, diseases, and drugs. "
        "Returns ranked items with stable source_ids for citations."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "genes": {**_STRING_ARRAY, "description": "HGNC gene symbols to match"},
            "variants": {
                "type": "array",
                "items": {"type": "string", "maxLength": 200},
                "maxItems": 20,
            },
            "disease": {"type": "string", "maxLength": 200},
            "drugs": _STRING_ARRAY,
            "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
        },
    },
    fn=_evidence_search,
)
