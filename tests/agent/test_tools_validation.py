"""Tool argument schemas reject bad input without invoking handlers."""

from __future__ import annotations

import uuid

import pytest

from secondlook.agent.tools import default_tools, execute
from secondlook.agent.tools.base import Tool, ToolContext, ToolResult

_called = False


def _boom(_ctx: ToolContext, _args: dict) -> ToolResult:
    global _called
    _called = True
    raise RuntimeError("fn should not run")


@pytest.fixture(autouse=True)
def reset_called():
    global _called
    _called = False
    yield
    _called = False


def test_default_tools_expose_six_handlers():
    names = {tool.name for tool in default_tools()}
    assert names == {
        "evidence_search",
        "trial_search",
        "literature_search",
        "access_pathways",
        "case_timeline",
        "trial_match",
    }


@pytest.mark.parametrize(
    "tool_name,bad_args",
    [
        ("evidence_search", {"genes": "not-a-list"}),
        ("evidence_search", {"k": 0}),
        ("evidence_search", {"genes": ["EGFR"], "extra": True}),
        ("trial_search", {"k": 21}),
        ("literature_search", {}),
        ("literature_search", {"query": "x" * 301}),
        ("access_pathways", {"drug": "x", "country": "jp"}),
        ("case_timeline", {"case_id": 123}),
    ],
)
def test_schema_rejects_invalid_arguments(tool_name, bad_args):
    tool = next(t for t in default_tools() if t.name == tool_name)
    probe = Tool(tool.name, tool.description, tool.parameters, _boom)
    result = execute(probe, bad_args, ToolContext())
    assert result.error and result.error.startswith("invalid arguments:")
    assert _called is False


def test_validate_rejects_missing_required():
    tool = next(t for t in default_tools() if t.name == "literature_search")
    probe = Tool(tool.name, tool.description, tool.parameters, _boom)
    result = execute(probe, {"k": 5}, ToolContext())
    assert "missing required" in (result.error or "")
    assert _called is False


def test_case_timeline_invalid_uuid_returns_error_not_raise():
    tool = next(t for t in default_tools() if t.name == "case_timeline")
    from query.fakes import FakeCase, FakeStore

    store = FakeStore(case=FakeCase(id=uuid.uuid4(), label="c", cancer_type="NSCLC"))
    result = execute(tool, {"case_id": "not-a-uuid"}, ToolContext(case_store=store))
    assert result.error
