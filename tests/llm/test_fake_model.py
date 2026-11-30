"""FakeChatModel scripted responses for offline tests."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from secondlook.llm import (
    Capabilities,
    GenerationParams,
    Message,
    ModelCapabilityError,
    ModelResponse,
)
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import ToolSpec


def test_fake_returns_script_in_order():
    fake = FakeChatModel([ModelResponse(text="one"), ModelResponse(text="two")])
    assert fake.generate([Message.user("a")]).text == "one"
    assert fake.generate([Message.user("b")]).text == "two"


def test_fake_callable_script_entry():
    def handler(
        messages: Sequence[Message],
        _params: GenerationParams | None,
        _tools: Sequence[ToolSpec] | None,
    ) -> ModelResponse:
        last = messages[-1].content
        return ModelResponse(text=f"echo:{last}")

    fake = FakeChatModel([handler])
    assert fake.generate([Message.user("ping")]).text == "echo:ping"


def test_fake_records_calls():
    fake = FakeChatModel([ModelResponse(text="x")])
    params = GenerationParams(temperature=0.5)
    tools = (ToolSpec(name="fn", description="d", parameters={}),)
    fake.generate([Message.user("q")], params=params, tools=tools)
    assert len(fake.calls) == 1
    msgs, recorded_params, recorded_tools = fake.calls[0]
    assert list(msgs) == [Message.user("q")]
    assert recorded_params == params
    assert recorded_tools == tools


def test_fake_raises_when_script_exhausted():
    fake = FakeChatModel([ModelResponse(text="only")])
    fake.generate([Message.user("once")])
    with pytest.raises(AssertionError, match="script exhausted"):
        fake.generate([Message.user("again")])


def test_fake_respects_capabilities():
    fake = FakeChatModel([], capabilities=Capabilities())
    with pytest.raises(ModelCapabilityError, match="tool"):
        fake.generate([Message.user("x")], tools=[ToolSpec("t", "d", {})])
