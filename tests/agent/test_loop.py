"""Offline tests for the agent loop (native tools, verification, budget, self-check)."""

from __future__ import annotations

import json

from agent.helpers import stub_evidence_tool

from secondlook.agent.budget import AgentBudget
from secondlook.agent.contract import Claim
from secondlook.agent.loop import run_agent
from secondlook.agent.tools.base import ToolContext
from secondlook.agent.verify import verify_claims
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.trace import InMemorySink, current_trace, start_trace
from secondlook.llm.types import Capabilities, ModelResponse, ToolCall


def test_native_happy_path_tool_then_final():
    tool = stub_evidence_tool()
    final = {
        "claims": [
            {"text": "EGFR T790M is documented.", "source_ids": ["test:ev-1"]},
        ],
        "insufficient_evidence": False,
    }

    def first_call(messages, _params, tools):
        assert tools is not None
        return ModelResponse(
            text="",
            tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={"genes": ["EGFR"]}),),
        )

    fake = FakeChatModel(
        [
            first_call,
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    result = run_agent(
        "What is EGFR T790M?",
        model=fake,
        tools=[tool],
        ctx=ToolContext(),
        self_check=False,
    )
    assert result.refusal is None
    assert len(result.claims) == 1
    assert "test:ev-1" in result.sources
    assert result.tool_calls[0].name == "evidence_search"
    assert result.tool_calls[0].ok is True
    assert result.steps == 2


def test_verifier_drops_unknown_and_uncited_claims():
    claims = (
        Claim(text="Good", source_ids=("test:ev-1",)),
        Claim(text="Bad id", source_ids=("fake:9",)),
        Claim(text="No ids", source_ids=()),
    )
    kept, dropped = verify_claims(claims, {"test:ev-1"})
    assert len(kept) == 1
    reasons = {d.reason for d in dropped}
    assert any(r == "uncited" for r in reasons)
    assert any(r.startswith("cites_unknown_source") for r in reasons)


def test_all_dropped_yields_no_verified_evidence():
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "Fabricated", "source_ids": ["not:real"]}],
        "insufficient_evidence": False,
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=False)
    assert result.refusal == "no_verified_evidence"


def test_prompted_json_call_result_final():
    tool = stub_evidence_tool()
    caps = Capabilities(tools=False, json_schema=True)
    call = {
        "action": "call",
        "tool": "evidence_search",
        "arguments": {"genes": ["EGFR"]},
    }
    final = {
        "action": "final",
        "claims": [{"text": "Found", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    fake = FakeChatModel(
        [
            ModelResponse(text=json.dumps(call), parsed_json=call),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ],
        capabilities=caps,
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=False)
    assert result.refusal is None
    assert result.claims[0].text == "Found"


def test_prompted_json_two_malformed_replies_protocol_error():
    caps = Capabilities(tools=False, json_schema=False)
    fake = FakeChatModel(
        [ModelResponse(text="not json"), ModelResponse(text="still not json")],
        capabilities=caps,
    )
    result = run_agent(
        "q",
        model=fake,
        tools=[stub_evidence_tool()],
        ctx=ToolContext(),
        self_check=False,
    )
    assert result.refusal == "model_protocol_error"


def test_prompted_json_one_repair_then_success():
    caps = Capabilities(tools=False, json_schema=True)
    final = {
        "action": "final",
        "claims": [],
        "insufficient_evidence": True,
    }
    fake = FakeChatModel(
        [
            ModelResponse(text="broken"),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ],
        capabilities=caps,
    )
    result = run_agent(
        "q",
        model=fake,
        tools=[stub_evidence_tool()],
        ctx=ToolContext(),
        self_check=False,
    )
    assert result.refusal == "insufficient_evidence"


def test_budget_exhausted_forces_final_or_refusal():
    tool = stub_evidence_tool()

    def always_tool(_messages, _params, tools):
        if tools is not None:
            return ModelResponse(
                text="",
                tool_calls=(ToolCall(id="x", name="evidence_search", arguments={}),),
            )
        return ModelResponse(text="not-json")

    fake = FakeChatModel([always_tool, always_tool])
    budget = AgentBudget(max_steps=3, max_tool_calls=1)
    result = run_agent(
        "q",
        model=fake,
        tools=[tool],
        ctx=ToolContext(),
        budget=budget,
        self_check=False,
    )
    assert result.refusal in {"budget_exhausted", "model_protocol_error"}


def test_budget_final_valid_accepted():
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "ok", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }

    def always_tool(_messages, _params, tools):
        return ModelResponse(
            text="",
            tool_calls=(ToolCall(id="x", name="evidence_search", arguments={}),),
        )

    fake = FakeChatModel(
        [
            always_tool,
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    budget = AgentBudget(max_tool_calls=1, max_steps=4)
    result = run_agent(
        "q",
        model=fake,
        tools=[tool],
        ctx=ToolContext(),
        budget=budget,
        self_check=False,
    )
    assert result.refusal is None
    assert result.claims


def test_self_check_removes_claim():
    tool = stub_evidence_tool()
    final = {
        "claims": [
            {"text": "Keep me", "source_ids": ["test:ev-1"]},
            {"text": "Drop me", "source_ids": ["test:ev-1"]},
        ],
        "insufficient_evidence": False,
    }
    decisions = {"decisions": [{"index": 2, "verdict": "remove", "reason": "weak"}]}
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
            ModelResponse(text=json.dumps(decisions), parsed_json=decisions),
        ]
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=True)
    assert len(result.claims) == 1
    assert result.claims[0].text == "Keep me"


def test_self_check_ignores_additions_and_unknown_indices():
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "Stable", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    decisions = {
        "decisions": [
            {"index": 99, "verdict": "remove", "reason": "bogus"},
            {"index": 1, "verdict": "keep", "reason": "ok"},
            {
                "index": 2,
                "verdict": "keep",
                "reason": "attempted new claim",
                "text": "New claim",
            },
        ]
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
            ModelResponse(text=json.dumps(decisions), parsed_json=decisions),
        ]
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=True)
    assert len(result.claims) == 1
    assert result.claims[0].text == "Stable"


def test_self_check_unusable_keeps_claims_with_note():
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "Only", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
            ModelResponse(text="not json"),
        ]
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=True)
    assert len(result.claims) == 1
    assert "self_check_unusable" in result.notes


def test_tool_error_does_not_crash_and_excludes_ids():
    tool = stub_evidence_tool(with_error=True)
    final = {
        "claims": [{"text": "No support", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": True,
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=False)
    assert result.tool_calls[0].ok is False
    assert result.refusal == "insufficient_evidence"


def test_trace_records_agent_span_without_question_text():
    sink = InMemorySink()
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "x", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    with start_trace("outer", sink=sink):
        question = "SECRET QUESTION TEXT"
        result = run_agent(question, model=fake, tools=[tool], ctx=ToolContext(), self_check=False)
    assert result.trace_id
    trace = sink.traces[0]
    payload = json.dumps(trace, default=lambda o: o.__dict__)
    assert "SECRET QUESTION TEXT" not in payload
    kinds = {s.kind for s in trace.spans}
    assert "agent" in kinds
    assert "tool" in kinds


def test_run_agent_starts_trace_when_none_active():
    tool = stub_evidence_tool()
    final = {
        "claims": [{"text": "x", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    fake = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )
    assert current_trace() is None
    result = run_agent("q", model=fake, tools=[tool], ctx=ToolContext(), self_check=False)
    assert result.trace_id


def test_only_tool_results_can_allow_a_source_id():
    """The verifier's allow-list must come from tool results alone; nothing a
    model writes can add to it."""
    import inspect

    from secondlook.agent import strategies

    source = inspect.getsource(strategies)
    assert source.count("allowed_source_ids.add(") == 1
    assert "def ingest_tool_result" in source
