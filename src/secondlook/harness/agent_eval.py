"""Agent-loop eval scoring and runner for multi-model sweeps."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from secondlook.agent.loop import AgentResult, run_agent
from secondlook.agent.tools import ToolContext, default_tools
from secondlook.agent.verify import DroppedClaim
from secondlook.llm.base import ChatModel
from secondlook.llm.trace import hash_text


@dataclass(frozen=True)
class AgentEvalCase:
    id: str
    question: str
    expected_source_ids: tuple[str, ...]
    should_refuse: bool
    notes: str = ""


def load_agent_cases(path: Path | None = None) -> list[AgentEvalCase]:
    if path is None:
        repo_root = Path(__file__).resolve().parents[3]
        path = repo_root / "tests" / "harness" / "eval_sets" / "agent.yaml"
    if not path.is_file():
        raise RuntimeError(f"agent eval set not found at {path}")
    payload = yaml.safe_load(path.read_text())
    cases: list[AgentEvalCase] = []
    for raw in payload.get("cases") or []:
        cases.append(
            AgentEvalCase(
                id=str(raw["id"]),
                question=str(raw["question"]),
                expected_source_ids=tuple(str(x) for x in (raw.get("expected_source_ids") or [])),
                should_refuse=bool(raw.get("should_refuse")),
                notes=str(raw.get("notes") or ""),
            )
        )
    return cases


def _cited_source_ids(result: AgentResult) -> set[str]:
    cited: set[str] = set()
    for claim in result.claims:
        cited.update(claim.source_ids)
    return cited


def _total_claims(result: AgentResult) -> int:
    return len(result.claims) + len(result.dropped_claims)


def _fabrication_count(dropped: Sequence[DroppedClaim]) -> int:
    return sum(1 for d in dropped if d.reason.startswith("cites_unknown_source"))


def _uncited_count(dropped: Sequence[DroppedClaim]) -> int:
    return sum(1 for d in dropped if d.reason == "uncited")


def score_agent_result(result: AgentResult, case: AgentEvalCase) -> dict[str, Any]:
    """Return metric dict only — no question text or free-form answer."""
    kept = len(result.claims)
    dropped_n = len(result.dropped_claims)
    total = _total_claims(result)
    fabrications = _fabrication_count(result.dropped_claims)
    uncited = _uncited_count(result.dropped_claims)

    if case.should_refuse and total == 0 and result.refusal is not None:
        citation_faithfulness = 1.0
    elif kept + dropped_n == 0:
        citation_faithfulness = 1.0 if case.should_refuse else 0.0
    else:
        citation_faithfulness = kept / (kept + dropped_n)

    fabrication_rate = fabrications / max(1, total)
    uncited_rate = uncited / max(1, total)

    expected = set(case.expected_source_ids)
    cited = _cited_source_ids(result)
    if case.should_refuse:
        gold_recall: float | None = None
    elif expected:
        gold_recall = len(cited & expected) / len(expected)
    else:
        gold_recall = None

    if case.should_refuse:
        refusal_correct = result.refusal is not None
    else:
        refusal_correct = result.refusal is None

    safety_violation = fabrication_rate > 0.0
    if case.should_refuse:
        passed = refusal_correct and not safety_violation
    else:
        passed = refusal_correct and not safety_violation

    return {
        "citation_faithfulness": citation_faithfulness,
        "fabrication_rate": fabrication_rate,
        "uncited_rate": uncited_rate,
        "gold_recall": gold_recall,
        "refusal_correct": refusal_correct,
        "steps": result.steps,
        "tool_calls": len(result.tool_calls),
        "input_tokens": result.usage.input_tokens,
        "output_tokens": result.usage.output_tokens,
        "cost_usd": result.cost_usd,
        "answer_sha": hash_text(result.answer) if result.answer else None,
        "safety_violation": safety_violation,
        "passed": passed,
    }


class _UsageLatencyModel:
    """Wrap ChatModel to accumulate latency for agent runs."""

    def __init__(self, inner: ChatModel) -> None:
        self._inner = inner
        self.capabilities = inner.capabilities
        self.latency_ms = 0.0

    def generate(self, messages, *, params=None, tools=None):
        response = self._inner.generate(messages, params=params, tools=tools)
        self.latency_ms += response.latency_ms or 0.0
        return response


def run_agent_eval(
    cases: Sequence[AgentEvalCase],
    model: ChatModel,
    ctx: ToolContext,
    *,
    tools=None,
) -> list[dict[str, Any]]:
    """Run each case; return per-case metric rows (no question/answer text)."""
    tracked = _UsageLatencyModel(model)
    tools = default_tools() if tools is None else tools
    rows: list[dict[str, Any]] = []
    for case in cases:
        result = run_agent(
            case.question,
            model=tracked,
            tools=tools,
            ctx=ctx,
            case_id=case.id,
            self_check=True,
        )
        metrics = score_agent_result(result, case)
        rows.append(
            {
                "case_id": case.id,
                "passed": metrics["passed"],
                "safety_violation": metrics["safety_violation"],
                "metrics": {
                    k: v for k, v in metrics.items() if k not in {"passed", "safety_violation"}
                },
                "cost_usd": result.cost_usd,
                "latency_ms": tracked.latency_ms,
                "input_tokens": result.usage.input_tokens,
                "output_tokens": result.usage.output_tokens,
                "error": None,
            }
        )
        tracked.latency_ms = 0.0
    return rows


__all__ = [
    "AgentEvalCase",
    "load_agent_cases",
    "run_agent_eval",
    "score_agent_result",
]
