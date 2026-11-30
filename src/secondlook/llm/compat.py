"""Adapters between ChatModel and the legacy LLMClient complete()-only interface."""

from __future__ import annotations

import time
from collections.abc import Sequence

from secondlook.llm.base import ChatModel, ModelCapabilityError, check_request_supported
from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolSpec,
)
from secondlook.synthesis.llm_client import LLMClient


class LegacyClientAdapter:
    """Expose a ChatModel as an LLMClient for existing synthesis and chat call sites."""

    def __init__(self, model: ChatModel) -> None:
        self._model = model

    def complete(self, prompt: str, *, system: str | None = None) -> str:
        messages: list[Message] = []
        if system:
            messages.append(Message.system(system))
        messages.append(Message.user(prompt))
        response = self._model.generate(messages)
        return response.text


class ClientChatModel:
    """ChatModel shim over any LLMClient — single user turn, plain text only."""

    def __init__(
        self,
        client: LLMClient,
        *,
        capabilities: Capabilities | None = None,
        model: str | None = None,
    ) -> None:
        self._client = client
        self.capabilities = capabilities if capabilities is not None else Capabilities()
        self._model_name = model

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        check_request_supported(self.capabilities, params, tools)

        if not messages:
            raise ModelCapabilityError("at least one message is required")

        idx = 0
        while idx < len(messages) and messages[idx].role == "system":
            idx += 1

        system_parts: list[str] = []
        for i in range(idx):
            system_parts.append(messages[i].content)
        system = "\n\n".join(system_parts) if system_parts else None

        rest = messages[idx:]
        if len(rest) != 1 or rest[0].role != "user":
            raise ModelCapabilityError(
                "legacy LLMClient adapter supports only optional system messages "
                "followed by a single user message"
            )

        prompt = rest[0].content
        started = time.perf_counter()
        text = self._client.complete(prompt, system=system)
        latency_ms = (time.perf_counter() - started) * 1000.0

        return ModelResponse(
            text=text,
            latency_ms=latency_ms,
            model=self._model_name,
        )
