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
    "dev_transcript_header",
]
