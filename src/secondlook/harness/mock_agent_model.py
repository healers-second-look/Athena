"""ChatModel stand-in so mock-outline / mock-terse can run agent eval offline."""

from __future__ import annotations

import json
from collections.abc import Sequence

from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolCall,
    Usage,
)


class MockAgentStandIn:
    """Minimal tool-then-refuse pattern for harness sweeps (no API keys)."""

    capabilities = Capabilities(tools=True, json_schema=True, on_prem=True)

    def __init__(self, *, model: str) -> None:
        self._model = model

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[object] | None = None,
    ) -> ModelResponse:
        del params
        has_tool_result = any(m.role == "tool" for m in messages)
        if tools and not has_tool_result:
            return ModelResponse(
                text="",
                tool_calls=(
                    ToolCall(
                        id="mock-call-1",
                        name="evidence_search",
                        arguments={"genes": [], "variants": [], "k": 5},
                    ),
                ),
                usage=Usage(8, 2),
                latency_ms=0.5,
                model=self._model,
            )
        payload = {"claims": [], "insufficient_evidence": True}
        return ModelResponse(
            text=json.dumps(payload),
            parsed_json=payload,
            usage=Usage(12, 6),
            latency_ms=0.5,
            model=self._model,
        )


__all__ = ["MockAgentStandIn"]
