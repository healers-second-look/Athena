"""Agent loop: tool budget, verification, optional self-check, structured answer."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from secondlook.agent.budget import AgentBudget
from secondlook.agent.contract import Claim
from secondlook.agent.self_check import run_self_check
from secondlook.agent.strategies import (
    build_strategy,
    initial_messages,
)
from secondlook.agent.tools import default_tools
from secondlook.agent.tools.base import Tool, ToolContext
from secondlook.agent.verify import DroppedClaim, check_claim_support, verify_claims
from secondlook.llm.base import ChatModel
from secondlook.llm.trace import current_trace, set_attributes, span, start_trace
from secondlook.llm.types import Usage

RefusalCode = Literal[
    "no_verified_evidence",
    "insufficient_evidence",
    "budget_exhausted",
    "model_protocol_error",
]

_REFUSAL_TEXT: dict[RefusalCode, str] = {
    "no_verified_evidence": "I cannot answer: no claims survived citation verification.",
    "insufficient_evidence": "The available evidence is insufficient to support a verified answer.",
    "budget_exhausted": "The agent budget was exhausted before a valid answer could be produced.",
    "model_protocol_error": "The model did not follow the required response protocol.",
}


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    ok: bool
    n_sources: int


@dataclass(frozen=True)
class AgentResult:
    answer: str
    claims: tuple[Claim, ...]
    dropped_claims: tuple[DroppedClaim, ...]
    refusal: RefusalCode | None
    sources: dict[str, object]
    tool_calls: tuple[ToolCallRecord, ...]
    steps: int
    usage: Usage
    cost_usd: float | None
    trace_id: str
    notes: tuple[str, ...]


def _render_answer(claims: Sequence[Claim]) -> str:
    return "\n".join(f"- {c.text} [{', '.join(c.source_ids)}]" for c in claims)


def run_agent(
    question: str,
    *,
    model: ChatModel,
    tools: Sequence[Tool] | None = None,
    ctx: ToolContext,
    case_id: str | None = None,
    budget: AgentBudget | None = None,
    self_check: bool = True,
) -> AgentResult:
    """Plan, call read-only tools within budget, verify claims, and answer or refuse."""
    active = current_trace()
    if active is None:
        with start_trace("agent_run") as trace:
            return _run_agent_body(
                question,
                model=model,
                tools=tools,
                ctx=ctx,
                case_id=case_id,
                budget=budget,
                self_check=self_check,
                trace_id=trace.trace_id,
            )
    return _run_agent_body(
        question,
        model=model,
        tools=tools,
        ctx=ctx,
        case_id=case_id,
        budget=budget,
        self_check=self_check,
        trace_id=active.trace_id,
    )


def _run_agent_body(
    question: str,
    *,
    model: ChatModel,
    tools: Sequence[Tool] | None,
    ctx: ToolContext,
    case_id: str | None,
    budget: AgentBudget | None,
    self_check: bool,
    trace_id: str,
) -> AgentResult:
    chosen = list(tools) if tools is not None else default_tools()
    limits = budget if budget is not None else AgentBudget()
    use_protocol = not model.capabilities.tools
    from secondlook.agent.tools import specs as tool_specs_fn

    tool_specs = tool_specs_fn(chosen)
    messages = initial_messages(
        question,
        case_id=case_id,
        use_protocol=use_protocol,
        tool_specs=tool_specs,
    )
    notes: list[str] = []

    with span(
        "agent", "run_agent", steps=0, tool_calls=0, kept=0, dropped=0, refusal=""
    ) as agent_span:
        strategy = build_strategy(model, chosen, ctx, limits)
        run = strategy.run(messages)

        if run.refusal == "model_protocol_error":
            return _refusal_result(
                run,
                limits,
                trace_id,
                "model_protocol_error",
                notes,
            )
        if run.refusal == "budget_exhausted":
            return _refusal_result(run, limits, trace_id, "budget_exhausted", notes)

        parsed = run.parsed
        if parsed is None:
            return _refusal_result(run, limits, trace_id, "model_protocol_error", notes)

        kept, dropped = verify_claims(parsed.claims, run.allowed_source_ids)
        kept, unsupported = check_claim_support(kept, run.source_items, question)
        dropped = (*dropped, *unsupported)
        if self_check and kept:
            kept, check_notes = run_self_check(model, kept, run.source_items, budget=limits)
            notes.extend(check_notes)

        refusal: RefusalCode | None = None
        if not kept:
            if parsed.insufficient_evidence:
                refusal = "insufficient_evidence"
            else:
                refusal = "no_verified_evidence"

        if refusal is not None:
            answer = _REFUSAL_TEXT[refusal]
        else:
            answer = _render_answer(kept)

        tool_call_records = tuple(
            ToolCallRecord(name=name, ok=ok, n_sources=n_sources)
            for name, ok, n_sources in run.tool_records
        )

        if agent_span is not None:
            set_attributes(
                steps=limits.steps,
                tool_calls=limits.tool_calls,
                kept=len(kept),
                dropped=len(dropped),
                refusal=refusal or "",
            )

        return AgentResult(
            answer=answer,
            claims=kept,
            dropped_claims=dropped,
            refusal=refusal,
            sources=dict(run.source_items),
            tool_calls=tool_call_records,
            steps=limits.steps,
            usage=limits.usage,
            cost_usd=limits.cost_usd,
            trace_id=trace_id,
            notes=tuple(notes),
        )


def _refusal_result(
    run,
    limits: AgentBudget,
    trace_id: str,
    code: RefusalCode,
    notes: list[str],
) -> AgentResult:
    tool_call_records = tuple(
        ToolCallRecord(name=name, ok=ok, n_sources=n_sources)
        for name, ok, n_sources in run.tool_records
    )
    return AgentResult(
        answer=_REFUSAL_TEXT[code],
        claims=(),
        dropped_claims=(),
        refusal=code,
        sources=dict(run.source_items),
        tool_calls=tool_call_records,
        steps=limits.steps,
        usage=limits.usage,
        cost_usd=limits.cost_usd,
        trace_id=trace_id,
        notes=tuple(notes),
    )


def build_agent_model(model_id: str) -> ChatModel:
    """Resolve a chat profile to a ChatModel (monkeypatch seam for tests)."""
    from secondlook.llm.registry import get_model

    return get_model(model_id)


__all__ = [
    "AgentBudget",
    "AgentResult",
    "ToolCallRecord",
    "build_agent_model",
    "run_agent",
]
