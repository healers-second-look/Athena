"""Answer JSON contract parsing and schema for structured agent output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_JSON_FENCE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```\s*$", re.IGNORECASE)

ANSWER_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string"},
                    "source_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "source_ids"],
            },
        },
        "insufficient_evidence": {"type": "boolean"},
    },
    "required": ["claims", "insufficient_evidence"],
}

SELF_CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "integer"},
                    "verdict": {"type": "string", "enum": ["keep", "remove"]},
                    "reason": {"type": "string"},
                },
                "required": ["index", "verdict", "reason"],
            },
        },
    },
    "required": ["decisions"],
}


@dataclass(frozen=True)
class Claim:
    text: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class ParsedAnswer:
    claims: tuple[Claim, ...]
    insufficient_evidence: bool


def strip_json_fences(text: str) -> str:
    """Remove optional markdown code fences around JSON."""
    stripped = text.strip()
    match = _JSON_FENCE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _normalize_claims(raw: Any) -> tuple[Claim, ...]:
    if not isinstance(raw, list):
        return ()
    claims: list[Claim] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        ids = entry.get("source_ids")
        if not isinstance(text, str):
            continue
        if not isinstance(ids, list):
            ids = []
        normalized_ids = tuple(
            str(item).strip() for item in ids if isinstance(item, (str, int)) and str(item).strip()
        )
        claims.append(Claim(text=text.strip(), source_ids=normalized_ids))
    return tuple(claims)


def parse_answer(payload: Any) -> ParsedAnswer | None:
    """Parse a dict or JSON string into the answer contract."""
    if isinstance(payload, str):
        try:
            payload = json.loads(strip_json_fences(payload))
        except json.JSONDecodeError:
            return None
    if not isinstance(payload, dict):
        return None
    if "claims" not in payload or "insufficient_evidence" not in payload:
        return None
    insufficient = payload["insufficient_evidence"]
    if not isinstance(insufficient, bool):
        return None
    claims = _normalize_claims(payload["claims"])
    return ParsedAnswer(claims=claims, insufficient_evidence=insufficient)


def parse_answer_response(response_text: str, parsed_json: Any = None) -> ParsedAnswer | None:
    if parsed_json is not None:
        parsed = parse_answer(parsed_json)
        if parsed is not None:
            return parsed
    return parse_answer(response_text)
