"""OpenAI-compatible chat-completions adapter implementing ChatModel."""

from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx

from secondlook.http_retry import with_retry
from secondlook.llm.base import check_messages_supported
from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolCall,
    ToolSpec,
    Usage,
)
from secondlook.synthesis.llm_client import LLMClientError

_BODY_EXCERPT_MAX = 300
_DEFAULT_CAPABILITIES = Capabilities(tools=True, json_schema=True)


def _safe_body_excerpt(text: str | None, api_key: str | None) -> str:
    excerpt = (text or "")[:_BODY_EXCERPT_MAX]
    if api_key:
        excerpt = excerpt.replace(api_key, "[REDACTED]")
    return excerpt


def _strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _parse_parsed_json(text: str) -> Any:
    stripped = _strip_json_fence(text)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _message_to_openai(msg: Message) -> dict[str, Any]:
    if msg.role == "assistant" and msg.tool_calls:
        tool_calls = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.name,
                    "arguments": json.dumps(tc.arguments),
                },
            }
            for tc in msg.tool_calls
        ]
        body: dict[str, Any] = {
            "role": "assistant",
            "content": msg.content if msg.content else None,
            "tool_calls": tool_calls,
        }
        return body
    if msg.role == "tool":
        return {
            "role": "tool",
            "tool_call_id": msg.tool_call_id,
            "content": msg.content,
        }
    if msg.role == "user" and msg.images:
        content: list[dict[str, Any]] = [{"type": "text", "text": msg.content}]
        for img in msg.images:
            b64 = base64.standard_b64encode(img.data).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{img.media_type};base64,{b64}"},
                }
            )
        return {"role": "user", "content": content}
    return {"role": msg.role, "content": msg.content}


def _build_request_body(
    model: str,
    messages: Sequence[Message],
    *,
    params: GenerationParams | None,
    tools: Sequence[ToolSpec] | None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [_message_to_openai(m) for m in messages],
    }
    if params is not None:
        if params.temperature is not None:
            body["temperature"] = params.temperature
        if params.max_tokens is not None:
            body["max_tokens"] = params.max_tokens
        if params.stop:
            body["stop"] = list(params.stop)
        if params.seed is not None:
            body["seed"] = params.seed
        if params.response_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "response",
                    "schema": params.response_schema,
                    "strict": True,
                },
            }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]
    return body


def _parse_tool_calls(raw_calls: Sequence[dict[str, Any]]) -> tuple[ToolCall, ...]:
    result: list[ToolCall] = []
    for item in raw_calls:
        fn = item.get("function") or {}
        name = fn.get("name") or ""
        call_id = item.get("id") or ""
        args_raw = fn.get("arguments", "{}")
        if isinstance(args_raw, dict):
            arguments = args_raw
        else:
            try:
                arguments = json.loads(args_raw)
            except json.JSONDecodeError as exc:
                raise LLMClientError(
                    f"tool call arguments are not valid JSON for {name!r}: {args_raw!r}"
                ) from exc
            if not isinstance(arguments, dict):
                raise LLMClientError(
                    f"tool call arguments must be a JSON object for {name!r}, got {type(arguments)}"
                )
        result.append(ToolCall(id=call_id, name=name, arguments=arguments))
    return tuple(result)


def _response_from_payload(
    payload: dict[str, Any],
    *,
    configured_model: str,
    response_schema_requested: bool,
) -> ModelResponse:
    choices = payload.get("choices") or []
    if not choices:
        raise LLMClientError("OpenAI-compatible response missing choices")
    message = choices[0].get("message") or {}
    finish_reason = choices[0].get("finish_reason")
    text = message.get("content")
    if text is None:
        text = ""
    raw_tool_calls = message.get("tool_calls") or []
    tool_calls = _parse_tool_calls(raw_tool_calls) if raw_tool_calls else ()

    usage_raw = payload.get("usage") or {}
    usage = Usage(
        input_tokens=int(usage_raw.get("prompt_tokens") or 0),
        output_tokens=int(usage_raw.get("completion_tokens") or 0),
    )
    model = payload.get("model") or configured_model
    parsed_json = _parse_parsed_json(text) if response_schema_requested else None
    return ModelResponse(
        text=text,
        tool_calls=tool_calls,
        parsed_json=parsed_json,
        usage=usage,
        model=model,
        finish_reason=finish_reason,
    )


class OpenAICompatibleChatModel:
    """Chat completions against any OpenAI-compatible HTTP endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        capabilities: Capabilities = _DEFAULT_CAPABILITIES,
        timeout_s: float = 180.0,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        attempts: int = 3,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.capabilities = capabilities
        self._timeout_s = timeout_s
        self._extra_headers = extra_headers or {}
        self._transport = transport
        self._attempts = attempts
        self._sleeper = sleeper
        self._http_client: httpx.Client | None = None

    @classmethod
    def from_env(cls, **kwargs: Any) -> OpenAICompatibleChatModel:
        base_url = os.environ.get("ATHENA_LLM_BASE_URL") or ""
        model = os.environ.get("ATHENA_LLM_MODEL")
        api_key = os.environ.get("ATHENA_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not base_url.rstrip("/"):
            raise LLMClientError("ATHENA_LLM_BASE_URL is required for openai_compatible")
        if not model:
            raise LLMClientError("ATHENA_LLM_MODEL is required for openai_compatible")
        return cls(base_url, model, api_key=api_key, **kwargs)

    def _client(self) -> httpx.Client:
        if self._http_client is None:
            if self._transport is not None:
                self._http_client = httpx.Client(transport=self._transport, timeout=self._timeout_s)
            else:
                self._http_client = httpx.Client(timeout=self._timeout_s)
        return self._http_client

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self._extra_headers}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        check_messages_supported(self.capabilities, messages, params, tools)
        body = _build_request_body(self.model, messages, params=params, tools=tools)
        url = f"{self.base_url}/chat/completions"
        headers = self._headers()
        response_schema_requested = params is not None and params.response_schema is not None
        started = time.perf_counter()

        def attempt() -> dict[str, Any]:
            client = self._client()
            try:
                response = client.post(url, json=body, headers=headers, timeout=self._timeout_s)
            except httpx.TransportError:
                raise
            if response.status_code >= 400:
                if response.status_code in {429, 500, 502, 503, 504}:
                    response.raise_for_status()
                excerpt = _safe_body_excerpt(response.text, self._api_key)
                raise LLMClientError(
                    f"OpenAI-compatible request failed with HTTP {response.status_code}: {excerpt}"
                )
            try:
                return response.json()
            except json.JSONDecodeError as exc:
                raise LLMClientError("OpenAI-compatible response was not valid JSON") from exc

        try:
            payload = with_retry(attempt, attempts=self._attempts, sleeper=self._sleeper)
        except httpx.HTTPError as exc:
            raise LLMClientError(f"OpenAI-compatible request failed for {url}") from exc

        latency_ms = (time.perf_counter() - started) * 1000.0
        result = _response_from_payload(
            payload,
            configured_model=self.model,
            response_schema_requested=response_schema_requested,
        )
        return ModelResponse(
            text=result.text,
            tool_calls=result.tool_calls,
            parsed_json=result.parsed_json,
            usage=result.usage,
            latency_ms=latency_ms,
            model=result.model,
            finish_reason=result.finish_reason,
        )
