"""Optional model pass that may only remove verified claims."""

from __future__ import annotations

import json
from collections.abc import Sequence

from secondlook.agent.budget import AgentBudget
from secondlook.agent.contract import SELF_CHECK_SCHEMA, Claim, strip_json_fences
from secondlook.llm.base import ChatModel
from secondlook.llm.prompts import get_prompt
from secondlook.llm.types import GenerationParams, Message, ModelResponse
from secondlook.synthesis.llm_client import LLMClientError


def _truncate(value: str, limit: int = 400) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def _evidence_block(
    claims: Sequence[Claim],
    source_items: dict[str, dict],
) -> str:
    lines: list[str] = []
    cited: set[str] = set()
    for claim in claims:
        cited.update(claim.source_ids)
    for sid in sorted(cited):
        item = source_items.get(sid, {})
        summary = item.get("summary") or item.get("text") or json.dumps(item, sort_keys=True)
        lines.append(f"[{sid}] {_truncate(str(summary))}")
    return "\n".join(lines)


def run_self_check(
    model: ChatModel,
    claims: tuple[Claim, ...],
    source_items: dict[str, dict],
    *,
    budget: AgentBudget | None = None,
) -> tuple[tuple[Claim, ...], tuple[str, ...]]:
    """Return claims after optional removals and any notes."""
    if not claims:
        return claims, ()

    numbered = "\n".join(
        f"{idx}. {c.text} [{', '.join(c.source_ids)}]" for idx, c in enumerate(claims, 1)
    )
    evidence = _evidence_block(claims, source_items)
    system = get_prompt("agent.self_check").text
    user = f"Claims:\n{numbered}\n\nEvidence:\n{evidence}"
    params = (
        GenerationParams(response_schema=SELF_CHECK_SCHEMA)
        if model.capabilities.json_schema
        else None
    )
    try:
        response = model.generate(
            [Message.system(system), Message.user(user)],
            params=params,
        )
        if budget is not None:
            budget.record_response(response)
    except LLMClientError:
        # A failed model call leaves the verified claims as they are; a bug in
        # our own code still surfaces instead of passing as "unavailable".
        return claims, ("self_check_unavailable",)

    decisions = _parse_decisions(response)
    if decisions is None:
        return claims, ("self_check_unusable",)

    remove: set[int] = set()
    for entry in decisions:
        if not isinstance(entry, dict):
            continue
        index = entry.get("index")
        verdict = entry.get("verdict")
        if not isinstance(index, int) or verdict not in {"keep", "remove"}:
            continue
        if verdict == "remove" and 1 <= index <= len(claims):
            remove.add(index)

    kept = tuple(c for idx, c in enumerate(claims, 1) if idx not in remove)
    return kept, ()


def _parse_decisions(response: ModelResponse) -> list[dict] | None:
    payload = response.parsed_json
    if not isinstance(payload, dict):
        try:
            payload = json.loads(strip_json_fences(response.text))
        except json.JSONDecodeError:
            return None
    if not isinstance(payload, dict):
        return None
    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        return None
    return decisions
