"""Response cache and CachedModel."""

from __future__ import annotations

import pytest

from secondlook.llm.cache import CachedModel, ResponseCache, cache_key
from secondlook.llm.profiles import ModelProfile
from secondlook.llm.registry import PricedModel
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import (
    GenerationParams,
    Message,
    ModelResponse,
    ToolCall,
    ToolSpec,
    Usage,
)
from secondlook.synthesis.llm_client import LLMClientError


def test_cache_hit_skips_inner(tmp_path):
    fake = FakeChatModel(
        [
            ModelResponse(text="once", usage=Usage(input_tokens=1, output_tokens=2)),
            ModelResponse(text="twice"),
        ]
    )
    profile = ModelProfile(name="p", adapter="mock-outline", model="mock-outline")
    inner = PricedModel(fake, profile)
    cache = ResponseCache(tmp_path / "c.db")
    model = CachedModel(inner, cache, "p")
    msgs = [Message.user("same")]
    r1 = model.generate(msgs)
    r2 = model.generate(msgs)
    assert r1.text == r2.text == "once"
    assert len(fake.calls) == 1


def test_cache_miss_on_different_params(tmp_path):
    fake = FakeChatModel([ModelResponse(text="a"), ModelResponse(text="b")])
    profile = ModelProfile(name="p", adapter="mock-outline", model="mock-outline")
    inner = PricedModel(fake, profile)
    cache = ResponseCache(tmp_path / "c.db")
    model = CachedModel(inner, cache, "p")
    model.generate([Message.user("x")], params=GenerationParams(temperature=0.1))
    model.generate([Message.user("x")], params=GenerationParams(temperature=0.2))
    assert len(fake.calls) == 2


def test_cache_round_trip_tool_calls_and_usage(tmp_path):
    resp = ModelResponse(
        text="t",
        tool_calls=(ToolCall(id="1", name="fn", arguments={"a": 1}),),
        usage=Usage(input_tokens=3, output_tokens=4),
    )
    fake = FakeChatModel([resp])
    profile = ModelProfile(name="p", adapter="mock-outline", model="mock-outline")
    cache = ResponseCache(tmp_path / "c.db")
    model = CachedModel(PricedModel(fake, profile), cache, "p")
    msgs = [Message.user("q")]
    first = model.generate(msgs)
    second = model.generate(msgs)
    assert second.tool_calls[0].arguments == {"a": 1}
    assert second.usage.input_tokens == 3
    assert first.profile == second.profile


def test_errors_not_cached(tmp_path):
    from secondlook.llm.types import Capabilities

    class FailOnce:
        capabilities = Capabilities()

        def __init__(self):
            self.calls = 0

        def generate(self, messages, *, params=None, tools=None):
            self.calls += 1
            if self.calls == 1:
                raise LLMClientError("fail")
            return ModelResponse(text="ok")

    inner = FailOnce()
    cache = ResponseCache(tmp_path / "c.db")
    model = CachedModel(inner, cache, "p")
    msgs = [Message.user("x")]
    with pytest.raises(LLMClientError):
        model.generate(msgs)
    assert cache.get(cache_key("p", msgs, None, None)) is None
    assert model.generate(msgs).text == "ok"


def test_cache_key_differs_for_tools():
    m = [Message.user("u")]
    k1 = cache_key("p", m, None, None)
    tools = [ToolSpec(name="t", description="d", parameters={"type": "object"})]
    k2 = cache_key("p", m, None, tools)
    assert k1 != k2
