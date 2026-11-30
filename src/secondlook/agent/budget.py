"""Deterministic step, tool-call, token, and cost limits for the agent loop."""

from __future__ import annotations

from dataclasses import dataclass, field

from secondlook.llm.types import ModelResponse, Usage


@dataclass
class AgentBudget:
    """Tracks consumption against fixed limits (no model calls)."""

    max_steps: int = 6
    max_tool_calls: int = 12
    max_cost_usd: float | None = None
    max_output_tokens: int | None = None
    steps: int = field(default=0, init=False)
    tool_calls: int = field(default=0, init=False)
    usage: Usage = field(default_factory=Usage, init=False)
    cost_usd: float | None = field(default=None, init=False)

    def record_response(self, response: ModelResponse) -> None:
        self.steps += 1
        self.usage = Usage(
            input_tokens=self.usage.input_tokens + response.usage.input_tokens,
            output_tokens=self.usage.output_tokens + response.usage.output_tokens,
        )
        if response.cost_usd is not None:
            base = self.cost_usd or 0.0
            self.cost_usd = base + response.cost_usd

    def record_tool_calls(self, n: int) -> None:
        self.tool_calls += n

    def can_step(self) -> bool:
        if self.steps >= self.max_steps:
            return False
        if (
            self.max_output_tokens is not None
            and self.usage.output_tokens >= self.max_output_tokens
        ):
            return False
        if self.max_cost_usd is not None and self.cost_usd is not None:
            if self.cost_usd >= self.max_cost_usd:
                return False
        return True

    def can_invoke_tools(self, n: int = 1) -> bool:
        if not self.can_step():
            return False
        return self.tool_calls + n <= self.max_tool_calls

    def exhausted(self) -> bool:
        return not self.can_step() or self.tool_calls >= self.max_tool_calls
