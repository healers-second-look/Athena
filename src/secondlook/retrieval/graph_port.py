"""Graph access protocol and default FalkorDB connection."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class GraphPort(Protocol):
    """Minimal graph client surface used by retrieval."""

    def query(self, cypher: str, params: dict | None = None) -> Any: ...


def connect_default_graph(graph_name: str | None = None) -> GraphPort:
    """Open the configured FalkorDB graph via Tier 1's connection helper."""
    from secondlook.tier1.graph_connection import connect_graph

    return connect_graph(graph_name)
