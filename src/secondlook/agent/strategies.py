"""Model interaction strategies (native tools vs prompted JSON protocol)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from secondlook.agent.budget import AgentBudget
from secondlook.agent.contract import ParsedAnswer, parse_answer, parse_answer_response
from secondlook.agent.prompting import prompted_protocol_text
from secondlook.agent.tools import execute, specs
from secondlook.agent.tools.base import Tool, ToolContext
from secondlook.llm.base import ChatModel
from secondlook.llm.prompts import get_prompt
from secondlook.llm.types import GenerationParams, Message, ModelResponse, ToolCall, ToolSpec

RefusalCode = Literal["model_protocol_error", "budget_exhausted"]

_PROTOCOL_REPAIR = "Reply with a single JSON object per the protocol."


@dataclass
class StrategyRun:
    messages: list[Message] = field(default_factory=list)
    parsed: ParsedAnswer | None = None
    refusal: RefusalCode | None = None
    allowed_source_ids: set[str] = field(default_factory=set)
    source_items: dict[str, dict[str, Any]] = field(default_factory=dict)
    tool_records: list[tuple[str, bool, int]] = field(default_factory=list)

    def ingest_tool_result(self, name: str, result) -> None:
        ok = result.error is None
        n_sources = len(result.source_ids) if ok else 0
        self.tool_records.append((name, ok, n_sources))
        if not ok:
            return
        for sid in result.source_ids:
            key = sid.strip()
            self.allowed_source_ids.add(key)
        for row in _items_from_content(result.content):
            sid = str(row.get("source_id", "")).strip()
            if sid:
                self.source_items[sid] = row


def _items_from_content(content: dict[str, Any]) -> list[dict[str, Any]]:
    items = content.get("items")
    if isinstance(items, list):
        return [row for row in items if isinstance(row, dict)]
    if content:
        return [content]
    return []


def _final_params(model: ChatModel) -> GenerationParams | None:
    if model.capabilities.json_schema:
        from secondlook.agent.contract import ANSWER_RESPONSE_SCHEMA

        return GenerationParams(response_schema=ANSWER_RESPONSE_SCHEMA)
    return None


def _request_final(
    model: ChatModel,
    messages: list[Message],
    budget: AgentBudget,
    *,
    reason: str,
) -> ModelResponse | None:
    if not budget.can_step():
        return None
    final_msgs = [
        *messages,
        Message.user(f"{reason}\n\n{get_prompt('agent.final_format').text}"),
    ]
    response = model.generate(final_msgs, params=_final_params(model), tools=None)
    budget.record_response(response)
    return response


def _tools_by_name(tools: Sequence[Tool]) -> dict[str, Tool]:
    return {tool.name: tool for tool in tools}


def _execute_calls(
    calls: tuple[ToolCall, ...],
    tools: Sequence[Tool],
    ctx: ToolContext,
    budget: AgentBudget,
    run: StrategyRun,
) -> list[Message]:
    tool_messages: list[Message] = []
    if not calls:
        return tool_messages
    if not budget.can_invoke_tools(len(calls)):
        return tool_messages
    budget.record_tool_calls(len(calls))
    by_name = _tools_by_name(tools)
    for call in calls:
        tool = by_name.get(call.name)
        if tool is None:
            payload = json.dumps(
                {"content": {}, "source_ids": [], "error": f"unknown tool {call.name!r}"},
                sort_keys=True,
            )
            run.tool_records.append((call.name, False, 0))
        else:
            result = execute(tool, call.arguments, ctx)
            run.ingest_tool_result(call.name, result)
            payload = result.to_message_text()
        tool_messages.append(Message.tool(payload, call.id, call.name))
    return tool_messages


class NativeToolStrategy:
    """Loop on native tool_calls until a parseable final JSON answer."""

    def __init__(
        self,
        model: ChatModel,
        tools: Sequence[Tool],
        ctx: ToolContext,
        budget: AgentBudget,
    ) -> None:
        self._model = model
        self._tools = tools
        self._ctx = ctx
        self._budget = budget
        self._tool_specs = specs(tools)

    def run(self, messages: list[Message]) -> StrategyRun:
        run = StrategyRun(messages=list(messages))
        asked_final_once = False
        forced_final = False

        while True:
            if self._budget.exhausted() and not forced_final:
                forced_final = True
                response = _request_final(
                    self._model,
                    run.messages,
                    self._budget,
                    reason="Tool budget exhausted; provide the final JSON answer now.",
                )
                if response is None:
                    run.refusal = "budget_exhausted"
                    return run
                run.parsed = parse_answer_response(response.text, response.parsed_json)
                if run.parsed is None:
                    run.refusal = "budget_exhausted"
                return run

            if not self._budget.can_step():
                run.refusal = "budget_exhausted"
                return run

            tool_list: Sequence[ToolSpec] | None = self._tool_specs
            if forced_final:
                tool_list = None

            response = self._model.generate(
                run.messages,
                params=_final_params(self._model) if forced_final else None,
                tools=tool_list if not forced_final else None,
            )
            self._budget.record_response(response)

            if response.tool_calls and not forced_final:
                if not self._budget.can_invoke_tools(len(response.tool_calls)):
                    forced_final = True
                    continue
                run.messages.append(
                    Message.assistant(response.text, tool_calls=response.tool_calls)
                )
                tool_msgs = _execute_calls(
                    response.tool_calls, self._tools, self._ctx, self._budget, run
                )
                run.messages.extend(tool_msgs)
                continue

            run.parsed = parse_answer_response(response.text, response.parsed_json)
            if run.parsed is not None:
                run.messages.append(Message.assistant(response.text))
                return run

            if asked_final_once:
                run.refusal = "model_protocol_error"
                return run

            asked_final_once = True
            run.messages.append(Message.assistant(response.text))
            run.messages.append(
                Message.user(get_prompt("agent.final_format").text),
            )


class PromptedJsonStrategy:
    """JSON action protocol for models without native tool calling."""

    def __init__(
        self,
        model: ChatModel,
        tools: Sequence[Tool],
        ctx: ToolContext,
        budget: AgentBudget,
    ) -> None:
        self._model = model
        self._tools = tools
        self._ctx = ctx
        self._budget = budget

    def run(self, messages: list[Message]) -> StrategyRun:
        run = StrategyRun(messages=list(messages))
        repair_sent = False
        forced_final = False

        while True:
            if self._budget.exhausted() and not forced_final:
                forced_final = True
                response = _request_final(
                    self._model,
                    run.messages,
                    self._budget,
                    reason="Step budget exhausted; provide the final JSON answer now.",
                )
                if response is None:
                    run.refusal = "budget_exhausted"
                    return run
                run.parsed = parse_answer_response(response.text, response.parsed_json)
                if run.parsed is None:
                    run.refusal = "budget_exhausted"
                return run

            if not self._budget.can_step():
                run.refusal = "budget_exhausted"
                return run

            response = self._model.generate(run.messages, params=None, tools=None)
            self._budget.record_response(response)
            action = _parse_action(response.text, response.parsed_json)

            if action is None:
                if repair_sent:
                    run.refusal = "model_protocol_error"
                    return run
                repair_sent = True
                run.messages.append(Message.assistant(response.text))
                run.messages.append(Message.user(_PROTOCOL_REPAIR))
                continue

            repair_sent = False
            kind = action.get("action")
            if kind == "final":
                run.parsed = parse_answer(action)
                run.messages.append(Message.assistant(response.text))
                return run

            if kind == "call":
                name = action.get("tool")
                arguments = action.get("arguments")
                if not isinstance(name, str) or not isinstance(arguments, dict):
                    if repair_sent:
                        run.refusal = "model_protocol_error"
                        return run
                    repair_sent = True
                    run.messages.append(Message.assistant(response.text))
                    run.messages.append(Message.user(_PROTOCOL_REPAIR))
                    continue
                if not self._budget.can_invoke_tools(1):
                    forced_final = True
                    continue
                self._budget.record_tool_calls(1)
                by_name = _tools_by_name(self._tools)
                tool = by_name.get(name)
                if tool is None:
                    payload = json.dumps(
                        {"content": {}, "source_ids": [], "error": f"unknown tool {name!r}"},
                        sort_keys=True,
                    )
                    run.tool_records.append((name, False, 0))
                else:
                    result = execute(tool, arguments, self._ctx)
                    run.ingest_tool_result(name, result)
                    payload = result.to_message_text()
                run.messages.append(Message.assistant(response.text))
                run.messages.append(Message.user(f"TOOL_RESULT {name}: {payload}"))
                continue

            if repair_sent:
                run.refusal = "model_protocol_error"
                return run
            repair_sent = True
            run.messages.append(Message.assistant(response.text))
            run.messages.append(Message.user(_PROTOCOL_REPAIR))


def _parse_action(text: str, parsed_json: Any = None) -> dict[str, Any] | None:
    if isinstance(parsed_json, dict) and "action" in parsed_json:
        return parsed_json
    try:
        from secondlook.agent.contract import strip_json_fences

        payload = json.loads(strip_json_fences(text))
    except json.JSONDecodeError:
        return None
    if isinstance(payload, dict) and "action" in payload:
        return payload
    return None


def build_strategy(
    model: ChatModel,
    tools: Sequence[Tool],
    ctx: ToolContext,
    budget: AgentBudget,
) -> NativeToolStrategy | PromptedJsonStrategy:
    if model.capabilities.tools:
        return NativeToolStrategy(model, tools, ctx, budget)
    return PromptedJsonStrategy(model, tools, ctx, budget)


def initial_messages(
    question: str, *, case_id: str | None, use_protocol: bool, tool_specs
) -> list[Message]:
    system = get_prompt("agent.system").text
    msgs = [Message.system(system)]
    user_parts = [question]
    if case_id:
        user_parts.append(
            f"You may use case_timeline or trial_match with case_id={case_id!r} when helpful."
        )
    if use_protocol:
        user_parts.append(prompted_protocol_text(tool_specs))
    msgs.append(Message.user("\n\n".join(user_parts)))
    return msgs
