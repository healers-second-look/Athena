"""Tool spans must not contain argument or result text."""

from __future__ import annotations

import dataclasses
import json

from retrieval.fake_graph import FakeGraph

from secondlook.agent.tools import ToolContext, execute, tool_by_name
from secondlook.llm.trace import InMemorySink, start_trace

DISTINCTIVE = "DISTINCTIVE-TOOL-ARG-7f3a9b2c1d4e"


def test_execute_span_excludes_argument_payload():
    graph = FakeGraph(rows_by_substring={"split(v.hgvs_p": []})
    tool = tool_by_name("literature_search")
    sink = InMemorySink()
    with start_trace("agent", sink=sink):
        execute(tool, {"query": DISTINCTIVE}, ToolContext(graph=graph))
    blob = json.dumps(dataclasses.asdict(sink.traces[0]))
    assert DISTINCTIVE not in blob
    tool_span = next(s for s in sink.traces[0].spans if s.kind == "tool")
    assert tool_span.name == "literature_search"
    assert "n_sources" in tool_span.attributes or tool_span.attributes.get("has_error") is not None
