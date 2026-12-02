"""Lookup regulatory expanded-access pathways for a resolved drug."""

from __future__ import annotations

from typing import Any

from secondlook.agent.tools.base import Tool, ToolContext, ToolResult
from secondlook.tier1.access_pathway_query import query_access_pathways

_COUNTRY_CODE = {"us": "US", "india": "IN"}


def _pathway_source_id(pathway_id: str) -> str:
    return f"pathway:{pathway_id}"


def _access_pathways(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    country_key = args["country"]
    country = _COUNTRY_CODE[country_key]
    if ctx.graph is None:
        from secondlook.tier1.graph_connection import connect_graph

        graph = connect_graph()
    else:
        graph = ctx.graph
    result = query_access_pathways(args["drug"], country, graph=graph)
    items = []
    for pathway in result.items:
        items.append(
            {
                "source_id": _pathway_source_id(pathway.pathway_id),
                "pathway_id": pathway.pathway_id,
                "country": pathway.country,
                "pathway_type": pathway.pathway_type,
                "instrument": pathway.instrument,
                "description": pathway.description,
                "source_url": pathway.source_url,
                "regulator": pathway.regulator,
                "precedent_strength": pathway.precedent_strength,
                "review_status": pathway.review_status,
                "resolved_drug_name": pathway.resolved_drug_name,
                "resolved_chembl_id": pathway.resolved_chembl_id,
            }
        )
    content = {"items": items, "empty_reason": result.empty_reason}
    source_ids = tuple(row["source_id"] for row in items)
    return ToolResult(content=content, source_ids=source_ids)


ACCESS_PATHWAYS = Tool(
    name="access_pathways",
    description=(
        "List expanded-access or compassionate-use regulatory pathways for a drug "
        "in the United States or India after resolving the drug identity on the graph."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "required": ["drug", "country"],
        "properties": {
            "drug": {"type": "string", "maxLength": 200},
            "country": {"type": "string", "enum": ["us", "india"]},
        },
    },
    fn=_access_pathways,
)
