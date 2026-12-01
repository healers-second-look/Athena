"""Native Anthropic Messages API adapter implementing ChatModel."""

from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Sequence
from typing import Any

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
from secondlook.synthesis.llm_client import DEFAULT_ANTHROPIC_MODEL, LLMClientError

_DEFAULT_CAPABILITIES = Capabilities(tools=True, json_schema=True)
_JSON_SCHEMA_INSTRUCTION = (
    "Respond with only valid JSON matching this schema (no markdown, no commentary):\n"
)


def _sdk_error_types() -> tuple[type[BaseException], ...]:
    """The SDK's base error, resolved only when an exception is already in flight.

    `anthropic.APIError` is the parent of RateLimitError, AuthenticationError,
    APIConnectionError, APITimeoutError and the other status errors, so catching
    it maps every SDK failure to LLMClientError. Anything else (a bug in our own
    code, a fake client's ValueError) propagates unchanged. Without the SDK
    installed there is nothing SDK-specific to catch.
    """
    try:
        import anthropic
    except ImportError:
        return ()
    return (anthropic.APIError,)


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


def _split_system(messages: Sequence[Message]) -> tuple[str, list[Message]]:
    system_parts: list[str] = []
    rest: list[Message] = []
    for msg in messages:
        if msg.role == "system":
            system_parts.append(msg.content)
        else:
            rest.append(msg)
    system = "\n\n".join(system_parts)
    return system, rest


def _message_to_anthropic_blocks(msg: Message) -> tuple[str, list[dict[str, Any]]]:
    if msg.role == "tool":
        block = {
            "type": "tool_result",
            "tool_use_id": msg.tool_call_id,
            "content": msg.content,
        }
        return "user", [block]
    if msg.role == "assistant":
        blocks: list[dict[str, Any]] = []
        if msg.content:
            blocks.append({"type": "text", "text": msg.content})
        for tc in msg.tool_calls:
            blocks.append(
                {
                    "type": "tool_use",
                    "id": tc.id,
                    "name": tc.name,
                    "input": tc.arguments,
                }
            )
        return "assistant", blocks
    if msg.role == "user":
        blocks: list[dict[str, Any]] = []
        for img in msg.images:
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": img.media_type,
                        "data": base64.standard_b64encode(img.data).decode("ascii"),
                    },
                }
            )
        blocks.append({"type": "text", "text": msg.content})
        return "user", blocks
    raise LLMClientError(f"unexpected message role after system extraction: {msg.role}")


def _merge_anthropic_messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for msg in messages:
        role, blocks = _message_to_anthropic_blocks(msg)
        if merged and merged[-1]["role"] == role:
            merged[-1]["content"].extend(blocks)
        else:
            merged.append({"role": role, "content": list(blocks)})
    return merged


def _blocks_to_response(
    content: Sequence[Any],
    *,
    stop_reason: str | None,
    usage_raw: Any,
    model: str,
    latency_ms: float,
    response_schema_requested: bool,
) -> ModelResponse:
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    for block in content:
        block_type = getattr(block, "type", None) or (
            block.get("type") if isinstance(block, dict) else None
        )
        if block_type == "text":
            text = getattr(block, "text", None)
            if text is None and isinstance(block, dict):
                text = block.get("text")
            if text:
                text_parts.append(text)
        elif block_type == "tool_use":
            raw_id = block.get("id") if isinstance(block, dict) else None
            call_id = getattr(block, "id", None) or raw_id
            name = getattr(block, "name", None) or (
                block.get("name") if isinstance(block, dict) else ""
            )
            arguments = getattr(block, "input", None)
            if arguments is None and isinstance(block, dict):
                arguments = block.get("input")
            if not isinstance(arguments, dict):
                arguments = {}
            tool_calls.append(ToolCall(id=call_id or "", name=name or "", arguments=arguments))

    text = "".join(text_parts)
    input_tokens = getattr(usage_raw, "input_tokens", None)
    output_tokens = getattr(usage_raw, "output_tokens", None)
    if input_tokens is None and isinstance(usage_raw, dict):
        input_tokens = usage_raw.get("input_tokens", 0)
    if output_tokens is None and isinstance(usage_raw, dict):
        output_tokens = usage_raw.get("output_tokens", 0)
    usage = Usage(input_tokens=int(input_tokens or 0), output_tokens=int(output_tokens or 0))
    parsed_json = _parse_parsed_json(text) if response_schema_requested else None
    return ModelResponse(
        text=text,
        tool_calls=tuple(tool_calls),
        parsed_json=parsed_json,
        usage=usage,
        latency_ms=latency_ms,
        model=model,
        finish_reason=stop_reason,
    )


class AnthropicChatModel:
    """Anthropic Messages API with multi-turn, tools, and schema-via-prompt."""

    def __init__(
        self,
        model: str | None = None,
        *,
        api_key: str | None = None,
        max_tokens_default: int = 4096,
        capabilities: Capabilities = _DEFAULT_CAPABILITIES,
        client: Any | None = None,
    ) -> None:
        self.model = model or os.environ.get("ATHENA_LLM_MODEL") or DEFAULT_ANTHROPIC_MODEL
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self._max_tokens_default = max_tokens_default
        self.capabilities = capabilities
        self._client = client

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        check_messages_supported(self.capabilities, messages, params, tools)
        system, rest = _split_system(messages)
        if params and params.response_schema is not None:
            schema_text = json.dumps(params.response_schema, indent=2)
            system = f"{system}\n\n{_JSON_SCHEMA_INSTRUCTION}{schema_text}".strip()

        sdk = self._client
        if sdk is None:
            import anthropic

            if self._api_key:
                sdk = anthropic.Anthropic(api_key=self._api_key)
            else:
                sdk = anthropic.Anthropic()
            self._client = sdk

        max_tokens = self._max_tokens_default
        if params and params.max_tokens is not None:
            max_tokens = params.max_tokens

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": _merge_anthropic_messages(rest),
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
        if params and params.temperature is not None:
            kwargs["temperature"] = params.temperature
        if params and params.stop:
            kwargs["stop_sequences"] = list(params.stop)

        response_schema_requested = params is not None and params.response_schema is not None
        started = time.perf_counter()
        try:
            message = sdk.messages.create(**kwargs)
        except _sdk_error_types() as exc:
            raise LLMClientError(f"Anthropic request failed ({type(exc).__name__}): {exc}") from exc

        latency_ms = (time.perf_counter() - started) * 1000.0
        return _blocks_to_response(
            message.content,
            stop_reason=message.stop_reason,
            usage_raw=message.usage,
            model=message.model,
            latency_ms=latency_ms,
            response_schema_requested=response_schema_requested,
        )
