"""Deterministic ChatModel implementations for offline tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from secondlook.llm.base import check_request_supported
from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolSpec,
)

ScriptEntry = (
    ModelResponse
    | Callable[
        [Sequence[Message], GenerationParams | None, Sequence[ToolSpec] | None],
        ModelResponse,
    ]
)

_DEFAULT_FAKE_CAPABILITIES = Capabilities(tools=True, json_schema=True)


class FakeChatModel:
    """Returns scripted responses in order and records every generate() call."""

    def __init__(
        self,
        script: Sequence[ScriptEntry],
        *,
        capabilities: Capabilities = _DEFAULT_FAKE_CAPABILITIES,
    ) -> None:
        self._script = list(script)
        self._next = 0
        self.capabilities = capabilities
        self.calls: list[
            tuple[Sequence[Message], GenerationParams | None, Sequence[ToolSpec] | None]
        ] = []

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        check_request_supported(self.capabilities, params, tools)
        # Copies, so a caller that reuses and mutates its list can't rewrite history.
        self.calls.append((tuple(messages), params, tuple(tools) if tools is not None else None))

        if self._next >= len(self._script):
            raise AssertionError(
                f"FakeChatModel script exhausted after {self._next} call(s); "
                "add more scripted responses"
            )

        entry = self._script[self._next]
        self._next += 1
        if callable(entry):
            return entry(messages, params, tools)
        return entry
