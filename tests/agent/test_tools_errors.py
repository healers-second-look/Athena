"""Expected tool failures map to ToolResult errors."""

from __future__ import annotations

import uuid

import pytest
from query.fakes import FakeCase, FakeStore
from retrieval.fake_graph import FakeGraph

from secondlook.agent.tools import ToolContext, execute, tool_by_name
from secondlook.agent.tools.base import Tool


def test_missing_case_store_errors():
    tool = tool_by_name("case_timeline")
    result = execute(tool, {"case_id": str(uuid.uuid4())}, ToolContext())
    assert result.error == "no case store configured"


def test_trial_match_unknown_case_errors():
    case_id = uuid.uuid4()
    store = FakeStore(case=FakeCase(id=case_id, label="C", cancer_type="NSCLC"))
    tool = tool_by_name("trial_match")
    other = uuid.uuid4()
    result = execute(tool, {"case_id": str(other)}, ToolContext(case_store=store))
    assert result.error == f"unknown case {other}"


def test_unknown_case_errors():
    case_id = uuid.uuid4()
    store = FakeStore(case=FakeCase(id=case_id, label="C", cancer_type="NSCLC"))
    tool = tool_by_name("case_timeline")
    other = uuid.uuid4()
    result = execute(tool, {"case_id": str(other)}, ToolContext(case_store=store))
    assert result.error == f"unknown case {other}"


def test_graph_oserror_becomes_tool_error():
    graph = FakeGraph(fail_on_substring={"Drug": OSError("graph down")})
    tool = tool_by_name("access_pathways")
    result = execute(tool, {"drug": "osimertinib", "country": "us"}, ToolContext(graph=graph))
    assert result.error == "graph down"
    assert result.source_ids == ()


def test_unexpected_programming_error_still_raises():
    def fn(_ctx, _args):
        raise RuntimeError("boom")

    probe = Tool(
        "probe",
        "x",
        {"type": "object", "additionalProperties": False, "properties": {}},
        fn,
    )
    with pytest.raises(RuntimeError, match="boom"):
        execute(probe, {}, ToolContext())
