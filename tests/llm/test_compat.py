"""Adapters between ChatModel and LLMClient."""

from __future__ import annotations

import pytest

from secondlook.chat.models import MockOutlineClient
from secondlook.llm import (
    ChatModel,
    ClientChatModel,
    GenerationParams,
    LegacyClientAdapter,
    Message,
    ModelCapabilityError,
    ModelResponse,
    ToolSpec,
)
from secondlook.llm.testing import FakeChatModel


def test_legacy_adapter_with_system_records_messages():
    fake = FakeChatModel([ModelResponse(text="hello back")])
    adapter = LegacyClientAdapter(fake)
    assert adapter.complete("hi", system="s") == "hello back"
    assert len(fake.calls) == 1
    messages, _params, _tools = fake.calls[0]
    assert len(messages) == 2
    assert messages[0] == Message.system("s")
    assert messages[1] == Message.user("hi")


def test_legacy_adapter_without_system_only_user():
    fake = FakeChatModel([ModelResponse(text="ok")])
    adapter = LegacyClientAdapter(fake)
    adapter.complete("only user")
    messages, _, _ = fake.calls[0]
    assert len(messages) == 1
    assert messages[0] == Message.user("only user")


def test_legacy_adapter_structurally_implements_llm_client():
    """LLMClient is not runtime_checkable; structural use is via .complete()."""
    adapter = LegacyClientAdapter(FakeChatModel([ModelResponse(text="x")]))
    assert adapter.complete("p") == "x"


def test_client_chat_model_matches_mock_outline_output():
    prompt = "What are EGFR resistance mutations?"
    mock = MockOutlineClient()
    expected = mock.complete(prompt, system="Be concise.")

    wrapped = ClientChatModel(mock, model="mock-outline")
    response = wrapped.generate([Message.system("Be concise."), Message.user(prompt)])

    assert response.text == expected
    assert response.latency_ms is not None
    assert response.latency_ms >= 0
    assert response.model == "mock-outline"


def test_client_chat_model_rejects_tools():
    wrapped = ClientChatModel(MockOutlineClient())
    tools = [ToolSpec(name="t", description="d", parameters={"type": "object"})]
    with pytest.raises(ModelCapabilityError, match="tool"):
        wrapped.generate([Message.user("hi")], tools=tools)


def test_client_chat_model_rejects_response_schema():
    wrapped = ClientChatModel(MockOutlineClient())
    params = GenerationParams(response_schema={"type": "object"})
    with pytest.raises(ModelCapabilityError, match="JSON-schema"):
        wrapped.generate([Message.user("hi")], params=params)


def test_client_chat_model_rejects_multi_turn():
    wrapped = ClientChatModel(MockOutlineClient())
    messages = [
        Message.user("first"),
        Message.assistant("reply"),
        Message.user("second"),
    ]
    with pytest.raises(ModelCapabilityError, match="single user"):
        wrapped.generate(messages)


def test_client_chat_model_rejects_trailing_non_user():
    wrapped = ClientChatModel(MockOutlineClient())
    messages = [Message.system("s"), Message.assistant("not a user turn")]
    with pytest.raises(ModelCapabilityError, match="single user"):
        wrapped.generate(messages)


def test_chat_model_runtime_checkable():
    assert isinstance(FakeChatModel([]), ChatModel)
    assert isinstance(ClientChatModel(MockOutlineClient()), ChatModel)
