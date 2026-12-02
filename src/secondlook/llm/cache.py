"""SQLite-backed response cache for ChatModel.generate()."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from secondlook.llm.base import ChatModel
from secondlook.llm.types import (
    GenerationParams,
    Message,
    ModelResponse,
    ToolCall,
    ToolSpec,
    Usage,
)


def _msg_to_dict(message: Message) -> dict[str, Any]:
    data: dict[str, Any] = {
        "role": message.role,
        "content": message.content,
        "tool_calls": [dataclasses.asdict(tc) for tc in message.tool_calls],
        "tool_call_id": message.tool_call_id,
        "name": message.name,
    }
    if message.images:
        data["images"] = [
            {"media_type": img.media_type, "sha256": img.sha256()} for img in message.images
        ]
    return data


def _tool_spec_to_dict(spec: ToolSpec) -> dict[str, Any]:
    return dataclasses.asdict(spec)


def _params_to_dict(params: GenerationParams | None) -> dict[str, Any] | None:
    if params is None:
        return None
    data = dataclasses.asdict(params)
    data["stop"] = list(params.stop)
    return data


def cache_key(
    profile_name: str,
    messages: Sequence[Message],
    params: GenerationParams | None,
    tools: Sequence[ToolSpec] | None,
) -> str:
    """Stable sha256 key from canonical JSON (never hash() on dataclasses)."""
    payload = {
        "profile": profile_name,
        "messages": [_msg_to_dict(m) for m in messages],
        "params": _params_to_dict(params),
        "tools": [_tool_spec_to_dict(t) for t in tools] if tools is not None else None,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _response_to_dict(response: ModelResponse) -> dict[str, Any]:
    return {
        "text": response.text,
        "tool_calls": [dataclasses.asdict(tc) for tc in response.tool_calls],
        "parsed_json": response.parsed_json,
        "usage": dataclasses.asdict(response.usage),
        "latency_ms": response.latency_ms,
        "cost_usd": response.cost_usd,
        "model": response.model,
        "profile": response.profile,
        "finish_reason": response.finish_reason,
    }


def _response_from_dict(data: dict[str, Any]) -> ModelResponse:
    tool_calls = tuple(
        ToolCall(id=tc["id"], name=tc["name"], arguments=tc["arguments"])
        for tc in data.get("tool_calls", [])
    )
    usage_raw = data.get("usage") or {}
    usage = Usage(
        input_tokens=int(usage_raw.get("input_tokens", 0)),
        output_tokens=int(usage_raw.get("output_tokens", 0)),
    )
    return ModelResponse(
        text=data["text"],
        tool_calls=tool_calls,
        parsed_json=data.get("parsed_json"),
        usage=usage,
        latency_ms=data.get("latency_ms"),
        cost_usd=data.get("cost_usd"),
        model=data.get("model"),
        profile=data.get("profile"),
        finish_reason=data.get("finish_reason"),
    )


class ResponseCache:
    """Persistent key-value cache keyed by cache_key()."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            conn.commit()

    def get(self, key: str) -> ModelResponse | None:
        with sqlite3.connect(self._path) as conn:
            row = conn.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        return _response_from_dict(json.loads(row[0]))

    def put(self, key: str, response: ModelResponse) -> None:
        payload = json.dumps(_response_to_dict(response), sort_keys=True)
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (key, value) VALUES (?, ?)",
                (key, payload),
            )
            conn.commit()


class CachedModel:
    """ChatModel wrapper that memoizes successful generate() responses."""

    def __init__(self, inner: ChatModel, cache: ResponseCache, profile_name: str) -> None:
        self._inner = inner
        self._cache = cache
        self._profile_name = profile_name
        self.capabilities = inner.capabilities

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        key = cache_key(self._profile_name, messages, params, tools)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        response = self._inner.generate(messages, params=params, tools=tools)
        self._cache.put(key, response)
        return response
