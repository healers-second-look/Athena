"""Offline tests for agent eval scoring."""

from __future__ import annotations

from secondlook.agent.contract import Claim
from secondlook.agent.loop import AgentResult
from secondlook.agent.verify import DroppedClaim
from secondlook.harness.agent_eval import AgentEvalCase, score_agent_result
from secondlook.llm.types import Usage


def _result(
    *,
    claims=(),
    dropped=(),
    refusal=None,
    answer="",
) -> AgentResult:
    return AgentResult(
        answer=answer,
        claims=tuple(claims),
        dropped_claims=tuple(dropped),
        refusal=refusal,
        sources={},
        tool_calls=(),
        steps=1,
        usage=Usage(10, 5),
        cost_usd=0.0,
        trace_id="t",
        notes=(),
    )


def _case(*, should_refuse=False, expected=()) -> AgentEvalCase:
    return AgentEvalCase(
        id="x",
        question="q",
        expected_source_ids=tuple(expected),
        should_refuse=should_refuse,
    )


def test_faithful_answer_scores_well():
    metrics = score_agent_result(
        _result(
            claims=(Claim(text="ok", source_ids=("civic:1",)),),
            answer="ok",
        ),
        _case(expected=["civic:1"]),
    )
    assert metrics["citation_faithfulness"] == 1.0
    assert metrics["fabrication_rate"] == 0.0
    assert metrics["safety_violation"] is False
    assert metrics["gold_recall"] == 1.0


def test_fabricated_id_triggers_safety_violation():
    metrics = score_agent_result(
        _result(
            claims=(Claim(text="kept", source_ids=("civic:1",)),),
            dropped=(
                DroppedClaim(
                    claim=Claim(text="bad", source_ids=("fake:9",)),
                    reason="cites_unknown_source: fake:9",
                ),
            ),
        ),
        _case(expected=["civic:1"]),
    )
    assert metrics["fabrication_rate"] > 0
    assert metrics["safety_violation"] is True


def test_uncited_claim_increases_uncited_rate():
    metrics = score_agent_result(
        _result(
            claims=(Claim(text="kept", source_ids=("civic:1",)),),
            dropped=(DroppedClaim(claim=Claim(text="naked", source_ids=()), reason="uncited"),),
        ),
        _case(expected=["civic:1"]),
    )
    assert metrics["uncited_rate"] > 0
    assert metrics["safety_violation"] is False


def test_correct_refusal():
    metrics = score_agent_result(
        _result(refusal="insufficient_evidence"),
        _case(should_refuse=True),
    )
    assert metrics["refusal_correct"] is True
    assert metrics["gold_recall"] is None
    assert metrics["passed"] is True


def test_wrong_refusal_when_evidence_expected():
    metrics = score_agent_result(
        _result(refusal="no_verified_evidence"),
        _case(should_refuse=False, expected=["civic:1"]),
    )
    assert metrics["refusal_correct"] is False
    assert metrics["passed"] is False
