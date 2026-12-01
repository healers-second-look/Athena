"""Dev-only fake STT and review-edit models (loopback + auth required)."""

from __future__ import annotations

import json
import os
import re
import warnings
from collections.abc import Sequence
from contextvars import ContextVar
from typing import Any

from secondlook.api.auth import AUTH_DISABLED_ENV
from secondlook.llm.speech import Transcript
from secondlook.llm.types import Capabilities, GenerationParams, Message, ModelResponse, ToolSpec

DEFAULT_BIND_HOST = "127.0.0.1"

ENV_FLAG = "ATHENA_DEV_FAKE_MODELS"
DEV_TRANSCRIPT_HEADER = "X-Dev-Transcript"

dev_transcript_header: ContextVar[str | None] = ContextVar("dev_transcript_header", default=None)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

_DEFAULT_TRANSCRIPT = "HER2 is two plus and ECOG is one"

_BIOMARKER_RE = re.compile(
    r"\b(?P<name>[A-Za-z0-9\-]+)\s+is\s+(?P<value>[^\.,;]+)",
    re.IGNORECASE,
)
_ECOG_RE = re.compile(
    r"\bECOG\s+(?:is|was)\s+(?P<n>\d+|one|two|three|four|five)\b",
    re.IGNORECASE,
)
_ACCEPT_RE = re.compile(r"\baccept\b\s+(?P<rest>.+)$", re.IGNORECASE)
_WORD_NUM = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}


def dev_fake_models_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "").strip().lower() in {"1", "true", "yes"}


def configure_dev_fake_models() -> None:
    """Refuse dev fake models unless explicitly enabled with auth on and loopback bind."""
    if not dev_fake_models_enabled():
        return
    if os.environ.get(AUTH_DISABLED_ENV, "").strip().lower() in {"1", "true", "yes"}:
        raise RuntimeError(
            f"{ENV_FLAG} requires API authentication enabled "
            f"(unset {AUTH_DISABLED_ENV} and set ATHENA_API_KEY)."
        )
    host = os.environ.get("ATHENA_API_HOST", DEFAULT_BIND_HOST).strip().lower()
    if host not in _LOOPBACK_HOSTS:
        raise RuntimeError(
            f"{ENV_FLAG} requires loopback bind (ATHENA_API_HOST=127.0.0.1); got {host!r}."
        )
    warnings.warn(
        f"{ENV_FLAG} is enabled: review transcribe/interpret use deterministic dev fakes. "
        "Never enable this on a reachable host.",
        stacklevel=2,
    )


class DevFakeSpeechModel:
    """FakeSpeechModel that returns header text or a fixed medical phrase."""

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        del audio, media_type, language, prompt
        hdr = dev_transcript_header.get()
        text = hdr.strip() if hdr and hdr.strip() else _DEFAULT_TRANSCRIPT
        return Transcript(text=text, language="en", duration_s=1.0)


def _word_num(token: str) -> int | None:
    t = token.strip().lower()
    if t.isdigit():
        return int(t)
    return _WORD_NUM.get(t)


def _proposal_rows(messages: Sequence[Message]) -> tuple[str, list[dict[str, Any]]]:
    for msg in reversed(messages):
        if msg.role != "user":
            continue
        try:
            payload = json.loads(msg.content)
        except (TypeError, json.JSONDecodeError):
            continue
        instruction = str(payload.get("instruction", ""))
        proposals = payload.get("proposals") or []
        if isinstance(proposals, list):
            return instruction, proposals
    return "", []


def _match_biomarker(instruction: str, proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    edits: list[dict[str, Any]] = []
    for m in _BIOMARKER_RE.finditer(instruction):
        name = m.group("name").upper()
        value = m.group("value").strip()
        if name == "ECOG":
            continue
        for p in proposals:
            if p.get("event_type") != "BIOMARKER_MEASURED":
                continue
            fields = p.get("fields") or {}
            if str(fields.get("name", "")).upper() == name:
                edits.append(
                    {
                        "proposal_id": str(p.get("id", "")),
                        "field": "value",
                        "new_value": value,
                    }
                )
                break
    return edits


def _match_ecog(instruction: str, proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    edits: list[dict[str, Any]] = []
    m = _ECOG_RE.search(instruction)
    if not m:
        return edits
    n = _word_num(m.group("n"))
    if n is None:
        return edits
    for p in proposals:
        if p.get("event_type") != "PERFORMANCE_STATUS":
            continue
        fields = p.get("fields") or {}
        if str(fields.get("scale", "")).upper() == "ECOG":
            edits.append(
                {
                    "proposal_id": str(p.get("id", "")),
                    "field": "value",
                    "new_value": n,
                }
            )
            break
    return edits


def _match_accept(instruction: str, proposals: list[dict[str, Any]]) -> list[str]:
    m = _ACCEPT_RE.search(instruction)
    if not m:
        return []
    needle = m.group("rest").strip().lower()
    out: list[str] = []
    for p in proposals:
        fields = p.get("fields") or {}
        blob = json.dumps(fields, sort_keys=True).lower()
        if needle and needle in blob:
            out.append(str(p.get("id", "")))
    return out


def dev_parse_review_instruction(
    instruction: str,
    proposals: list[dict[str, Any]],
) -> dict[str, Any]:
    """Tiny rule-based parser for local dev without a chat model."""
    inst = instruction.strip()
    if not inst:
        return {"edits": [], "accept": [], "reject": [], "new": [], "unclear": "empty instruction"}

    edits = _match_biomarker(inst, proposals) + _match_ecog(inst, proposals)
    accept = _match_accept(inst, proposals)
    unclear = None
    if not edits and not accept:
        unclear = "Could not map instruction to a proposal in view."
    return {
        "edits": edits,
        "accept": accept,
        "reject": [],
        "new": [],
        "unclear": unclear,
    }


_DEV_SCRIPTED_SOURCES: dict[str, dict[str, Any]] = {
    "civic:310": {
        "title": "PIK3CA E542K — CIViC evidence",
        "summary": "Documented variant evidence in harness_check.",
        "evidence_level": "B",
        "citation_url": "https://civicdb.org/evidence/310",
        "kind": "evidence_item",
        "gene": "PIK3CA",
        "variant": "E542K",
    },
    "civic:311": {
        "title": "PIK3CA E542K — additional CIViC item",
        "summary": "Supporting documented evidence.",
        "evidence_level": "B",
        "citation_url": "https://civicdb.org/evidence/311",
        "kind": "evidence_item",
        "gene": "PIK3CA",
        "variant": "E542K",
    },
    "civic:241": {
        "title": "ERBB2 (HER2) — CIViC evidence",
        "summary": "HER2 alteration evidence.",
        "evidence_level": "B",
        "citation_url": "https://civicdb.org/evidence/241",
        "kind": "evidence_item",
        "gene": "ERBB2",
        "variant": "amplification",
    },
}


def _fetch_graph_source(graph: Any, source_id: str) -> dict[str, Any] | None:
    if graph is None:
        return None
    try:
        cypher = (
            "MATCH (e) WHERE coalesce(e.id, e.source_id, e.registry_id) = $id "
            "RETURN e.title, e.summary, e.evidence_level, e.citation_url, "
            "labels(e), e.gene, e.variant, e.drug, e.disease"
        )
        rows = graph.query(cypher, params={"id": source_id}).result_set
        if not rows:
            return None
        row = rows[0]
        labels = row[4] or []
        kind = "trial" if "Trial" in labels else "evidence_item"
        return {
            "title": str(row[0] or source_id),
            "summary": str(row[1] or "Documented in knowledge graph."),
            "evidence_level": row[2],
            "citation_url": row[3],
            "kind": kind,
            "gene": row[5],
            "variant": row[6],
            "drug": row[7],
            "disease": row[8],
        }
    except (OSError, ConnectionError, LookupError, ValueError, AttributeError, TypeError):
        return None


def _source_bundle(graph: Any, source_ids: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for sid in source_ids:
        stub = _DEV_SCRIPTED_SOURCES.get(sid)
        live = _fetch_graph_source(graph, sid)
        if live:
            merged = {k: v for k, v in live.items() if v is not None}
            out[sid] = {**stub, **merged} if stub else live
        elif stub:
            out[sid] = dict(stub)
        else:
            out[sid] = {
                "title": sid,
                "summary": "Scripted dev source.",
                "kind": "evidence_item",
            }
    return out


def dev_scripted_agent_result(question: str, *, graph: Any = None) -> Any:
    """Deterministic agent answers for local dev (cites harness_check ids when possible)."""
    from secondlook.agent.contract import Claim
    from secondlook.agent.loop import AgentResult
    from secondlook.agent.verify import DroppedClaim
    from secondlook.llm.types import Usage

    q = question.strip().lower()
    if "zzfake" in q or "mxxphantom" in q:
        return AgentResult(
            answer="",
            claims=(),
            dropped_claims=(),
            refusal="no_verified_evidence",
            sources={},
            tool_calls=(),
            steps=1,
            usage=Usage(),
            cost_usd=0.0,
            trace_id="dev-fake-refusal",
            notes=(),
        )
    if "budget_exhausted" in q or q.startswith("trigger budget"):
        return AgentResult(
            answer="",
            claims=(),
            dropped_claims=(),
            refusal="budget_exhausted",
            sources={},
            tool_calls=(),
            steps=1,
            usage=Usage(),
            cost_usd=0.0,
            trace_id="dev-fake-budget",
            notes=(),
        )
    if "removed claim" in q or "drop one claim" in q:
        kept = Claim(
            text="Alpelisib has documented evidence for PIK3CA E542K in breast cancer.",
            source_ids=("civic:310",),
        )
        dropped = Claim(
            text="This claim has no graph support and must be removed.",
            source_ids=("civic:999999",),
        )
        sources = _source_bundle(graph, ("civic:310",))
        return AgentResult(
            answer=(
                "- Alpelisib has documented evidence for PIK3CA E542K in breast cancer. [civic:310]"
            ),
            claims=(kept,),
            dropped_claims=(DroppedClaim(claim=dropped, reason="source_not_in_tool_results"),),
            refusal=None,
            sources=sources,
            tool_calls=(),
            steps=2,
            usage=Usage(),
            cost_usd=0.0,
            trace_id="dev-fake-dropped",
            notes=(),
        )
    if "her2" in q or "erbb2" in q:
        sids = ("civic:241",)
        text = (
            "Documented evidence items describe ERBB2 (HER2) alterations relevant to breast cancer."
        )
        claims = (Claim(text=text, source_ids=sids),)
        sources = _source_bundle(graph, sids)
    elif "palbociclib" in q or "pik3ca" in q or "e542k" in q:
        sids = ("civic:310", "civic:311")
        text = (
            "After progression on palbociclib, documented evidence in the graph includes "
            "PIK3CA E542K-linked items that physicians may review alongside the case record."
        )
        claims = (Claim(text=text, source_ids=sids),)
        sources = _source_bundle(graph, sids)
    else:
        sids = ("civic:310",)
        text = "CIViC documents PIK3CA E542K variant evidence for physician review."
        claims = (Claim(text=text, source_ids=sids),)
        sources = _source_bundle(graph, sids)

    answer = f"- {claims[0].text} [{sids[0]}]"
    return AgentResult(
        answer=answer,
        claims=claims,
        dropped_claims=(),
        refusal=None,
        sources=sources,
        tool_calls=(),
        steps=2,
        usage=Usage(),
        cost_usd=0.0,
        trace_id="dev-fake-scripted",
        notes=(),
    )


class DevFakeReviewChatModel:
    """FakeChatModel that maps familiar dev phrases to review_edit JSON."""

    def __init__(self) -> None:
        self.capabilities = Capabilities(json_schema=True)
        self.calls: list[tuple] = []

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        del params, tools
        instruction, proposals = _proposal_rows(messages)
        parsed = dev_parse_review_instruction(instruction, proposals)
        return ModelResponse(text=json.dumps(parsed), model="dev-fake-review-edit")


__all__ = [
    "DEV_TRANSCRIPT_HEADER",
    "DevFakeReviewChatModel",
    "DevFakeSpeechModel",
    "configure_dev_fake_models",
    "dev_fake_models_enabled",
    "dev_parse_review_instruction",
    "dev_scripted_agent_result",
    "dev_transcript_header",
]
