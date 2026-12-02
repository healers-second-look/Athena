"""ChatModel protocol and capability checks for the provider-agnostic LLM layer."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolSpec,
)
from secondlook.synthesis.llm_client import LLMClientError


class ModelCapabilityError(LLMClientError):
    """Request requires capabilities the model does not advertise."""


def check_request_supported(
    capabilities: Capabilities,
    params: GenerationParams | None,
    tools: Sequence[ToolSpec] | None,
) -> None:
    """Raise ModelCapabilityError when params or tools exceed advertised support."""
    if tools and not capabilities.tools:
        raise ModelCapabilityError("this model does not support tool calling")
    if params and params.response_schema is not None and not capabilities.json_schema:
        raise ModelCapabilityError("this model does not support JSON-schema output")


def check_messages_supported(
    capabilities: Capabilities,
    messages: Sequence[Message],
    params: GenerationParams | None,
    tools: Sequence[ToolSpec] | None,
) -> None:
    """Raise ModelCapabilityError when the request exceeds advertised support."""
    check_request_supported(capabilities, params, tools)
    if any(msg.images for msg in messages) and not capabilities.vision:
        raise ModelCapabilityError("this model does not support vision / image input")


@runtime_checkable
class ChatModel(Protocol):
    capabilities: Capabilities

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse: ...
