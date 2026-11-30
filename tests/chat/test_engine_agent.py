"""Chat engine agent mode behind ATHENA_CHAT_AGENT."""

from __future__ import annotations

import json

from agent.helpers import stub_evidence_tool

from secondlook.agent.loop import run_agent as agent_run
from secondlook.chat.engine import run_turn
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import ModelResponse, ToolCall


def test_agent_mode_off_matches_standard(monkeypatch):
    monkeypatch.delenv("ATHENA_CHAT_AGENT", raising=False)
    standard = run_turn("What is EGFR T790M?", model_id="mock-outline")
    agent = run_turn("What is EGFR T790M?", model_id="mock-outline", mode="agent")
    assert standard.content == agent.content
    assert standard.as_dict().keys() == agent.as_dict().keys()


def test_agent_mode_on_uses_agent_pipeline(monkeypatch):
    monkeypatch.setenv("ATHENA_CHAT_AGENT", "1")

    final = {
        "claims": [{"text": "Agent answer", "source_ids": ["test:ev-1"]}],
        "insufficient_evidence": False,
    }
    fake_model = FakeChatModel(
        [
            ModelResponse(
                text="",
                tool_calls=(ToolCall(id="c1", name="evidence_search", arguments={}),),
            ),
            ModelResponse(text=json.dumps(final), parsed_json=final),
        ]
    )

    def fake_build(_model_id: str):
        return fake_model

    def fake_run(question, *, model, ctx, case_id=None, **kwargs):
        del kwargs
        return agent_run(
            question,
            model=model,
            tools=[stub_evidence_tool()],
            ctx=ctx,
            case_id=case_id,
            self_check=False,
        )

    monkeypatch.setattr("secondlook.agent.loop.build_agent_model", fake_build)
    monkeypatch.setattr("secondlook.agent.loop.run_agent", fake_run)
    monkeypatch.setattr(
        "secondlook.chat.engine._graph_for_agent",
        lambda: None,
    )

    result = run_turn("Question?", model_id="mock-outline", mode="agent")
    assert "Agent answer" in result.content
    assert result.agent_trace_id
    assert result.agent_claims
    assert result.sources
    assert result.sources[0]["source_id"] == "test:ev-1"
    assert "citation_index" in result.sources[0]
    data = result.as_dict()
    assert "agent_claims" in data
    assert "agent_trace_id" in data


def test_standard_as_dict_unchanged_without_agent_fields():
    result = run_turn("What is EGFR T790M?", model_id="mock-terse")
    data = result.as_dict()
    for key in ("agent_claims", "agent_dropped", "agent_refusal", "agent_trace_id"):
        assert key not in data
