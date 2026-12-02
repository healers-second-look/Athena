"""Chat engine -- the one function the API route calls (Phases 1-6).

`run_turn` coordinates:
- Entity extraction (via plugins / variant-normalizer)
- Knowledge graph facts (Phase 4)
- Live FalkorDB retrieval grounding (Phase 6)
- Plugin transformations (Phase 3)
- Model execution (Phase 2)
- Citation-count enforcement on the model's own output (issue #124)
"""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from secondlook.chat.case_context import CaseSnapshot, describe_case
from secondlook.chat.knowledge import describe_context, retrieve_evidence_for_turn
from secondlook.chat.models import CONTEXT_MARKER, DEFAULT_MODEL_ID, SOURCE_MARKER, build_client
from secondlook.chat.plugins import Turn, apply_attachments, apply_post_retrieval_attachments
from secondlook.llm.prompts import get_prompt

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM = get_prompt("chat.system").text

# Issue #124: DEFAULT_SYSTEM above is only an instruction. Issue #107's fix
# (SOURCE_MARKER/CONTEXT_MARKER, `models._split_prompt`) makes it
# structurally impossible for the two mock clients to conflate context with
# sources -- they just template the prompt back. A real generative model has
# no such structural guarantee; it can still state a source count, or cite a
# bracket index, that the turn never actually retrieved. `citation_overclaim`
# below is the real backstop -- checked against `run_turn`'s output, not
# trusted from the prompt. `synthesis/citation_gate.py` plays the same role
# for the other pipeline, but its rule ("every sentence must carry a
# resolvable [ref:id] marker or be dropped") assumes the model never writes a
# legitimate uncited sentence -- chat's system prompt explicitly wants an
# honest, uncited "no source exists for this" disclaimer, so a per-sentence
# drop would shred that disclaimer along with any real fabrication. This
# checks the claim itself instead: did the model ever state or cite more
# sources than `turn.sources` actually holds. `harness/adapters/
# chat_citation.py`'s eval harness imports this exact function, not a
# lookalike copy, so the eval and the real enforcement can never drift apart.
_BRACKET_INDEX = re.compile(r"\[(\d+)\]")
_STATED_SOURCE_COUNT = re.compile(
    r"\b(\d+)\s+(?:retrieved\s+|attached\s+)?sources?\b", re.IGNORECASE
)


def citation_overclaim(content: str, source_count: int) -> str | None:
    """None if `content` never claims more sources than `source_count`,
    else a human-readable description of the overclaim.

    Two independent checks, either one enough to flag: a stated count
    ("3 retrieved sources") higher than `source_count`, or a cited bracket
    index (`[4]`) higher than `source_count`. A blunt regex check, not NLP
    -- same posture `harness/adapters/synthesis.py`'s
    SAFETY_LANGUAGE_PATTERNS documents for its own keyword check. It exists
    to catch the known #107-class failure mode cheaply, not to parse
    arbitrary prose perfectly.
    """
    stated = [int(n) for n in _STATED_SOURCE_COUNT.findall(content)]
    if stated and max(stated) > source_count:
        return f"stated {max(stated)} source(s) but only {source_count} were retrieved"
    cited = [int(n) for n in _BRACKET_INDEX.findall(content)]
    if cited and max(cited) > source_count:
        return f"cited [{max(cited)}] but only {source_count} source(s) were retrieved"
    return None


@dataclass
class TurnResult:
    """What the API sends back for one chat turn."""

    id: str
    role: str  # "assistant"
    content: str
    model_id: str
    timestamp: float
    entities: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    context_lines: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    sources_count: int = 0
    agent_claims: list[dict] | None = None
    agent_dropped: list[dict] | None = None
    agent_refusal: str | None = None
    agent_trace_id: str | None = None

    def as_dict(self) -> dict:
        data = asdict(self)
        for key in ("agent_claims", "agent_dropped", "agent_refusal", "agent_trace_id"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


def build_prompt(
    question: str, context_lines: list[str], source_lines: list[str] | None = None
) -> str:
    """Assemble the prompt the model actually sees.

    `context_lines` (plugin annotations, KG-context facts) and
    `source_lines` (genuinely retrieved evidence, `run_turn`'s numbered
    citations) render under separate markers -- see `models._split_prompt`
    for why the distinction is load-bearing, not cosmetic (issue #107).
    """
    parts = [question]
    if source_lines:
        parts.append("")
        parts.append(SOURCE_MARKER)
        for line in source_lines:
            parts.append(f"- {line}")
    if context_lines:
        parts.append("")
        parts.append(CONTEXT_MARKER)
        for line in context_lines:
            parts.append(f"- {line}")
    return "\n".join(parts)


def _agent_mode_enabled() -> bool:
    return os.environ.get("ATHENA_CHAT_AGENT", "").strip().lower() in {"1", "true", "yes"}


def _graph_for_agent():
    try:
        from secondlook.chat.knowledge import _graph

        return _graph(None)
    except Exception:  # noqa: BLE001
        return None


def run_turn(
    message: str,
    *,
    model_id: str = DEFAULT_MODEL_ID,
    attachment_ids: list[str] | None = None,
    context_id: str | None = None,
    case_id: str | None = None,
    case_state_loader: Callable[[str], CaseSnapshot | None] | None = None,
    system: str | None = None,
    sources_override: list[dict] | None = None,
    extra_context_lines: list[str] | None = None,
    mode: str = "standard",
) -> TurnResult:
    """Execute one chat turn end-to-end (Phases 1-6).

    `sources_override` / `extra_context_lines` exist for the diff-first study's
    chat arm (issue #136): the "retrieved" sources are the case's own findings
    rather than a FalkorDB lookup, so the reviewer chats about exactly the
    content the other arms show. Passing `sources_override` skips graph
    retrieval entirely; `citation_overclaim` below still checks the model's
    output against those sources, so the #124 backstop applies unchanged.
    """
    turn = Turn(
        message=message,
        system_prompt=system or DEFAULT_SYSTEM,
    )

    # Phase 3 attachments pre-processing (e.g. variant-normalizer extracts entities)
    if attachment_ids:
        apply_attachments(turn, attachment_ids)

    # Phase 4: KG context facts
    if context_id:
        kg_lines = describe_context(context_id)
        turn.context_lines.extend(kg_lines)

    # Patient case facts -- CONTEXT, never sources (issue #107).
    if case_id:
        _attach_case_context(turn, case_id, case_state_loader)

    if extra_context_lines:
        turn.context_lines.extend(extra_context_lines)

    # Phase 6: Live FalkorDB evidence retrieval
    if sources_override is not None:
        retrieved_sources = list(sources_override)
    else:
        retrieved_sources = retrieve_evidence_for_turn(
            entities=turn.entities,
            context_id=context_id,
            limit=turn.max_sources,
        )
    turn.sources = retrieved_sources

    if attachment_ids:
        apply_post_retrieval_attachments(turn, attachment_ids)
    if turn.sources:
        turn.notes.append(f"retrieval attached {len(turn.sources)} live source(s)")

    if mode == "agent" and _agent_mode_enabled():
        return _run_agent_turn(
            turn,
            model_id=model_id,
            case_id=case_id,
        )

    # Numbered citation lines for genuinely retrieved sources -- kept out of
    # turn.context_lines on purpose (issue #107): that list also holds
    # plugin annotations and KG-context facts, neither of which is evidence,
    # and a model counting "how many lines were in the prompt" as "how many
    # sources were retrieved" will confidently cite a plugin's own note.
    def _level_label(src: dict) -> str:
        level = src.get("evidence_level")
        return f"Level {level}" if level else "Level unknown"

    source_lines = [
        f"[{src['citation_index']}] ({_level_label(src)}, "
        f"PMID {src.get('pmid', 'N/A')}) {src.get('title', '')}: "
        f"{src.get('summary', '')} [Ref: {src.get('citation_url', '')}]"
        for src in retrieved_sources
    ]

    # Build prompt and call model
    prompt = build_prompt(turn.message, turn.context_lines, source_lines)
    client = build_client(model_id)
    content = client.complete(prompt, system=turn.system_prompt)

    # Issue #124: the real enforcement backstop, not just DEFAULT_SYSTEM's
    # instruction. A model that overclaims has its answer withheld -- never
    # shown as if it were trustworthy -- and the violation is recorded,
    # never silently dropped, mirroring citation_gate.py's own "count and
    # return" rule for the other pipeline.
    violation = citation_overclaim(content, len(turn.sources))
    if violation:
        turn.notes.append(f"citation gate withheld model output -- {violation}")
        content = (
            f"This model's answer overstated the retrieved evidence ({violation}) "
            "and was withheld rather than shown. "
            f"Only {len(turn.sources)} source(s) were actually retrieved for this "
            "turn -- see the sources panel for what's real."
        )

    return TurnResult(
        id=str(uuid.uuid4()),
        role="assistant",
        content=content,
        model_id=model_id,
        timestamp=time.time(),
        entities=turn.entities,
        notes=turn.notes,
        context_lines=turn.context_lines,
        sources=turn.sources,
        sources_count=len(turn.sources),
    )


def _run_agent_turn(
    turn: Turn,
    *,
    model_id: str,
    case_id: str | None,
) -> TurnResult:
    from secondlook.agent.loop import build_agent_model, run_agent
    from secondlook.agent.sources import agent_sources_to_chat
    from secondlook.agent.tools import ToolContext

    graph = _graph_for_agent()
    ctx = ToolContext(graph=graph)
    model = build_agent_model(model_id)
    agent_result = run_agent(
        turn.message,
        model=model,
        ctx=ctx,
        case_id=case_id,
    )
    cited_ids: list[str] = []
    for claim in agent_result.claims:
        for sid in claim.source_ids:
            if sid not in cited_ids:
                cited_ids.append(sid)
    sources = agent_sources_to_chat(
        {k: v for k, v in agent_result.sources.items() if isinstance(v, dict)},
        tuple(cited_ids),
    )
    agent_claims = [{"text": c.text, "source_ids": list(c.source_ids)} for c in agent_result.claims]
    agent_dropped = [
        {
            "text": d.claim.text,
            "source_ids": list(d.claim.source_ids),
            "reason": d.reason,
        }
        for d in agent_result.dropped_claims
    ]
    return TurnResult(
        id=str(uuid.uuid4()),
        role="assistant",
        content=agent_result.answer,
        model_id=model_id,
        timestamp=time.time(),
        entities=turn.entities,
        notes=list(turn.notes),
        context_lines=turn.context_lines,
        sources=sources,
        sources_count=len(sources),
        agent_claims=agent_claims,
        agent_dropped=agent_dropped,
        agent_refusal=agent_result.refusal,
        agent_trace_id=agent_result.trace_id,
    )


_CASE_LOAD_NOTE = "case record could not be loaded"


def _attach_case_context(
    turn: Turn,
    case_id: str,
    case_state_loader: Callable[[str], CaseSnapshot | None] | None,
) -> None:
    """Fold current case state into `turn.context_lines`, or note the miss.

    Mirrors `GraphUnavailable` handling in `chat/knowledge.py`: a missing
    or unreachable case must not raise out of `run_turn`.
    """
    try:
        snapshot = case_state_loader(case_id) if case_state_loader is not None else None
        if snapshot is None:
            turn.notes.append(_CASE_LOAD_NOTE)
            return
        turn.context_lines.extend(describe_case(snapshot))
    except Exception as exc:  # noqa: BLE001
        logger.warning("case %s unavailable: %s", case_id, exc)
        turn.notes.append(f"{_CASE_LOAD_NOTE}: {exc}")


__all__ = ["DEFAULT_SYSTEM", "TurnResult", "build_prompt", "citation_overclaim", "run_turn"]
