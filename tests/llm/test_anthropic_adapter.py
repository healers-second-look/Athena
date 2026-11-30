"""Offline tests for AnthropicChatModel."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import pytest

from secondlook.llm.adapters import AnthropicChatModel
from secondlook.llm.base import ChatModel, ModelCapabilityError
from secondlook.llm.types import Capabilities, GenerationParams, Message, ToolCall, ToolSpec

_SCHEMA = {"type": "object", "properties": {"v": {"type": "integer"}}}


@dataclass
class _FakeUsage:
    input_tokens: int
    output_tokens: int


class _FakeAnthropicClient:
    """Records messages.create kwargs and returns scripted payloads."""

    def __init__(self, response_content: list[Any], *, stop_reason: str = "end_turn") -> None:
        self.last_kwargs: dict[str, Any] | None = None
        self._response_content = response_content
        self._stop_reason = stop_reason

    @property
    def messages(self) -> _FakeAnthropicClient:
        return self

    def create(self, **kwargs: Any) -> Any:
        self.last_kwargs = kwargs

        @dataclass
        class _Msg:
            content: list[Any]
            stop_reason: str
            usage: _FakeUsage
            model: str

        return _Msg(
            content=self._response_content,
            stop_reason=self._stop_reason,
            usage=_FakeUsage(input_tokens=3, output_tokens=7),
            model="claude-test",
        )


def test_request_kwargs_system_tools_and_max_tokens():
    fake = _FakeAnthropicClient([{"type": "text", "text": "ok"}])
    model = AnthropicChatModel("claude-test", client=fake)
    tools = [
        ToolSpec(
            name="search",
            description="Search",
            parameters={"type": "object", "properties": {}},
        )
    ]
    messages = [
        Message.system("sys-a"),
        Message.system("sys-b"),
        Message.user("hello"),
        Message.assistant(
            "calling",
            tool_calls=(ToolCall(id="tu1", name="search", arguments={"q": "x"}),),
        ),
        Message.tool("found", tool_call_id="tu1", name="search"),
        Message.user("thanks"),
    ]
    model.generate(messages, params=GenerationParams(max_tokens=512), tools=tools)
    assert fake.last_kwargs is not None
    kw = fake.last_kwargs
    assert kw["model"] == "claude-test"
    assert kw["max_tokens"] == 512
    assert kw["system"] == "sys-a\n\nsys-b"
    assert kw["tools"] == [
        {
            "name": "search",
            "description": "Search",
            "input_schema": {"type": "object", "properties": {}},
        }
    ]
    roles = [m["role"] for m in kw["messages"]]
    assert roles == ["user", "assistant", "user"]
    assistant_blocks = kw["messages"][1]["content"]
    assert assistant_blocks[0] == {"type": "text", "text": "calling"}
    assert assistant_blocks[1]["type"] == "tool_use"
    merged_user = kw["messages"][2]["content"]
    assert merged_user[0]["type"] == "tool_result"
    assert merged_user[0]["tool_use_id"] == "tu1"
    assert merged_user[1] == {"type": "text", "text": "thanks"}


def test_default_max_tokens_4096():
    fake = _FakeAnthropicClient([{"type": "text", "text": "ok"}])
    model = AnthropicChatModel(client=fake)
    model.generate([Message.user("hi")])
    assert fake.last_kwargs is not None
    assert fake.last_kwargs["max_tokens"] == 4096


def test_response_text_and_tool_use():
    content = [
        {"type": "text", "text": "partial "},
        {"type": "text", "text": "text"},
        {"type": "tool_use", "id": "id1", "name": "fn", "input": {"a": 1}},
    ]
    fake = _FakeAnthropicClient(content, stop_reason="tool_use")
    model = AnthropicChatModel(client=fake)
    response = model.generate([Message.user("go")])

    assert response.text == "partial text"
    assert response.tool_calls == (ToolCall(id="id1", name="fn", arguments={"a": 1}),)
    assert response.usage.input_tokens == 3
    assert response.usage.output_tokens == 7
    assert response.finish_reason == "tool_use"
    assert response.model == "claude-test"
    assert response.latency_ms is not None


def test_json_schema_instruction_and_parsed_json():
    fake = _FakeAnthropicClient([{"type": "text", "text": '{"v": 42}'}])
    model = AnthropicChatModel(client=fake)
    response = model.generate(
        [Message.system("base"), Message.user("x")],
        params=GenerationParams(response_schema=_SCHEMA),
    )
    assert fake.last_kwargs is not None
    assert "Respond with only valid JSON" in fake.last_kwargs["system"]
    assert json.dumps(_SCHEMA, indent=2) in fake.last_kwargs["system"]
    assert response.parsed_json == {"v": 42}


def _raising_client(exc: BaseException) -> Any:
    class _ErrClient:
        @property
        def messages(self) -> _ErrClient:
            return self

        def create(self, **_kwargs: Any) -> Any:
            raise exc

    return _ErrClient()


def _sdk_errors() -> list[BaseException]:
    anthropic = pytest.importorskip("anthropic")
    httpx = pytest.importorskip("httpx")
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return [
        anthropic.APIConnectionError(request=request),
        anthropic.APITimeoutError(request=request),
        anthropic.RateLimitError(
            "rate limited", response=httpx.Response(429, request=request), body=None
        ),
        anthropic.AuthenticationError(
            "bad key", response=httpx.Response(401, request=request), body=None
        ),
        anthropic.InternalServerError(
            "overloaded", response=httpx.Response(529, request=request), body=None
        ),
    ]


@pytest.mark.parametrize("index", range(5))
def test_every_sdk_error_maps_to_llm_client_error(index: int):
    """Real SDK errors are subclasses of anthropic.APIError with their own names
    (RateLimitError, AuthenticationError, ...); all of them must map."""
    from secondlook.synthesis.llm_client import LLMClientError

    exc = _sdk_errors()[index]
    model = AnthropicChatModel(client=_raising_client(exc))
    with pytest.raises(LLMClientError, match="Anthropic request failed") as caught:
        model.generate([Message.user("x")])
    assert caught.value.__cause__ is exc


def test_non_sdk_errors_propagate_unchanged():
    model = AnthropicChatModel(client=_raising_client(ValueError("our own bug")))
    with pytest.raises(ValueError, match="our own bug"):
        model.generate([Message.user("x")])


def test_capability_errors():
    fake = _FakeAnthropicClient([{"type": "text", "text": "x"}])
    model = AnthropicChatModel(client=fake, capabilities=Capabilities())
    with pytest.raises(ModelCapabilityError, match="tool"):
        model.generate([Message.user("x")], tools=[ToolSpec("t", "d", {})])
    with pytest.raises(ModelCapabilityError, match="JSON-schema"):
        model.generate(
            [Message.user("x")],
            params=GenerationParams(response_schema={"type": "object"}),
        )


def test_isinstance_chat_model():
    fake = _FakeAnthropicClient([{"type": "text", "text": "x"}])
    assert isinstance(AnthropicChatModel(client=fake), ChatModel)


def test_adapters_import_without_anthropic_sdk_in_subprocess():
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    script = (
        "import sys\n"
        "mods = set(sys.modules)\n"
        "import secondlook.llm.adapters  # noqa: F401\n"
        "new = set(sys.modules) - mods\n"
        "assert not any(m == 'anthropic' or m.startswith('anthropic.') for m in new)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=root,
        env=env,
    )
    assert result.returncode == 0, result.stderr
