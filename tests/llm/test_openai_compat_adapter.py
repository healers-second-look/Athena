"""Offline tests for OpenAICompatibleChatModel."""

from __future__ import annotations

import json

import httpx
import pytest

from secondlook.llm.adapters import OpenAICompatibleChatModel
from secondlook.llm.base import ChatModel, ModelCapabilityError
from secondlook.llm.types import Capabilities, GenerationParams, Message, ToolCall, ToolSpec
from secondlook.synthesis.llm_client import LLMClientError

_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}
_SECRET_KEY = "sk-test-secret-key-never-in-errors"


def test_two_turn_request_body_with_tools_and_schema():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 2},
                "model": "test-model",
            },
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "configured-model",
        transport=httpx.MockTransport(handler),
    )
    tools = [ToolSpec(name="lookup", description="Look up", parameters={"type": "object"})]
    messages = [
        Message.system("sys"),
        Message.user("hello"),
        Message.assistant("hi"),
        Message.user("again"),
    ]
    params = GenerationParams(
        temperature=0.2,
        max_tokens=100,
        seed=42,
        response_schema=_SCHEMA,
    )
    model.generate(messages, params=params, tools=tools)

    assert captured["body"] == {
        "model": "configured-model",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
            {"role": "user", "content": "again"},
        ],
        "temperature": 0.2,
        "max_tokens": 100,
        "seed": 42,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "lookup",
                    "description": "Look up",
                    "parameters": {"type": "object"},
                },
            }
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "response", "schema": _SCHEMA, "strict": True},
        },
    }


def test_tool_calls_response_mapping():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "remote-model",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "lookup",
                                        "arguments": '{"q": "EGFR"}',
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "fallback",
        transport=httpx.MockTransport(handler),
    )
    response = model.generate([Message.user("run tool")])

    assert response.tool_calls == (ToolCall(id="call_1", name="lookup", arguments={"q": "EGFR"}),)
    assert response.usage.input_tokens == 10
    assert response.usage.output_tokens == 5
    assert response.finish_reason == "tool_calls"
    assert response.model == "remote-model"
    assert response.latency_ms is not None
    assert response.latency_ms > 0


def test_tool_result_round_trip_serialisation():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]},
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    messages = [
        Message.assistant(
            "",
            tool_calls=(ToolCall(id="c1", name="fn", arguments={"x": 1}),),
        ),
        Message.tool("result", tool_call_id="c1", name="fn"),
    ]
    model.generate(messages)

    assert captured["body"]["messages"] == [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "fn", "arguments": '{"x": 1}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "result"},
    ]


def test_retry_429_then_success():
    attempts = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
        )

    sleeper_calls: list[float] = []

    def noop_sleep(seconds: float) -> None:
        sleeper_calls.append(seconds)

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
        sleeper=noop_sleep,
    )
    response = model.generate([Message.user("hi")])
    assert response.text == "ok"
    assert attempts["n"] == 2
    assert sleeper_calls == [0.5]


def test_400_raises_without_retry():
    attempts = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(400, text="bad request")

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LLMClientError, match="HTTP 400"):
        model.generate([Message.user("x")])
    assert attempts["n"] == 1


def test_malformed_tool_arguments_raise():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "1",
                                    "function": {"name": "t", "arguments": "not-json"},
                                }
                            ]
                        }
                    }
                ]
            },
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LLMClientError, match="valid JSON"):
        model.generate([Message.user("x")])


def test_api_key_never_in_error_message():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=f"rejected bearer {_SECRET_KEY}")

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        api_key=_SECRET_KEY,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LLMClientError) as err:
        model.generate([Message.user("x")])
    assert _SECRET_KEY not in str(err.value)


def test_response_schema_parses_fenced_json():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"answer": "yes"}\n```',
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    response = model.generate(
        [Message.user("x")],
        params=GenerationParams(response_schema=_SCHEMA),
    )
    assert response.parsed_json == {"answer": "yes"}


def test_response_schema_non_json_leaves_parsed_none():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "nope"}, "finish_reason": "stop"}]},
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    response = model.generate(
        [Message.user("x")],
        params=GenerationParams(response_schema=_SCHEMA),
    )
    assert response.parsed_json is None


def test_capability_errors():
    limited = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        capabilities=Capabilities(),
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={"choices": [{"message": {"content": "x"}}]},
            )
        ),
    )
    with pytest.raises(ModelCapabilityError, match="tool"):
        limited.generate([Message.user("x")], tools=[ToolSpec("t", "d", {})])
    with pytest.raises(ModelCapabilityError, match="JSON-schema"):
        limited.generate(
            [Message.user("x")],
            params=GenerationParams(response_schema={"type": "object"}),
        )


def test_isinstance_chat_model():
    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})
        ),
    )
    assert isinstance(model, ChatModel)


def test_from_env_missing_raises(monkeypatch):
    monkeypatch.delenv("ATHENA_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("ATHENA_LLM_MODEL", raising=False)
    with pytest.raises(LLMClientError, match="ATHENA_LLM_BASE_URL"):
        OpenAICompatibleChatModel.from_env()
