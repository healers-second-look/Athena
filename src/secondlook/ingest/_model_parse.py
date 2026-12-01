"""Parse and repair model JSON for ingest extraction (no document text in errors)."""

from __future__ import annotations

import json
import re
from typing import Any

from secondlook.llm.base import ChatModel
from secondlook.llm.prompts import get_prompt
from secondlook.llm.types import GenerationParams, ImagePart, Message, ModelResponse

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)

EXTRACTION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "event_type": {"type": "string"},
                    "occurred_at": {"type": ["string", "null"]},
                    "fields": {
                        "type": "object",
                        "additionalProperties": {
                            "type": "object",
                            "properties": {
                                "value": {},
                                "confidence": {"type": "number"},
                                "quote": {"type": "string"},
                                "page": {"type": ["integer", "null"]},
                            },
                            "required": ["value", "confidence", "quote"],
                        },
                    },
                },
                "required": ["event_type", "fields"],
            },
        }
    },
    "required": ["events"],
    "additionalProperties": False,
}


def strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def parse_extraction_payload(raw: str | Any) -> list[dict[str, Any]] | None:
    """Return normalised event dicts or None when unparseable."""
    data: Any
    if isinstance(raw, dict):
        data = raw
    else:
        if not isinstance(raw, str):
            return None
        stripped = strip_json_fence(raw)
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    events = data.get("events")
    if not isinstance(events, list):
        return None
    out: list[dict[str, Any]] = []
    for item in events:
        if not isinstance(item, dict):
            return None
        if not isinstance(item.get("event_type"), str):
            return None
        fields = item.get("fields")
        if not isinstance(fields, dict):
            return None
        out.append(item)
    return out


def call_extraction_model(
    model: ChatModel,
    *,
    prompt_name: str,
    user_body: str,
    images: tuple[ImagePart, ...] = (),
) -> tuple[list[dict[str, Any]] | None, str, list[ModelResponse]]:
    """Call model with optional schema; one repair retry; return events or failure reason."""
    prompt = get_prompt(prompt_name)
    # Deterministic decoding: extraction should be reproducible, not creative.
    params = GenerationParams(temperature=0.0)
    if model.capabilities.json_schema:
        params = GenerationParams(temperature=0.0, response_schema=EXTRACTION_RESPONSE_SCHEMA)

    user_msg = Message.user_with_images(user_body, images) if images else Message.user(user_body)
    messages = [Message.system(prompt.text), user_msg]
    responses: list[ModelResponse] = []
    response = model.generate(messages, params=params)
    responses.append(response)

    events = None
    if response.parsed_json:
        events = parse_extraction_payload(response.parsed_json)
    if events is None:
        events = parse_extraction_payload(response.text)
    if events is not None:
        return events, "", responses

    repair = get_prompt("ingest.extract.repair")
    repair_messages = [
        Message.system(repair.text),
        Message.user("The previous model output was not valid JSON matching the contract."),
    ]
    repaired = model.generate(repair_messages, params=params)
    responses.append(repaired)
    if repaired.parsed_json:
        events = parse_extraction_payload(repaired.parsed_json)
    if events is None:
        events = parse_extraction_payload(repaired.text)
    if events is not None:
        return events, "", responses

    return None, "unparseable_model_output", responses


__all__ = [
    "EXTRACTION_RESPONSE_SCHEMA",
    "call_extraction_model",
    "parse_extraction_payload",
    "strip_json_fence",
]
