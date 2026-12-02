"""Registry: PricedModel, FallbackChatModel, get_model."""

from __future__ import annotations

import pytest

from secondlook.llm.base import ModelCapabilityError
from secondlook.llm.compat import ClientChatModel
from secondlook.llm.profiles import ModelProfile
from secondlook.llm.registry import (
    FallbackChatModel,
    PricedModel,
    build_model,
    get_model,
)
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.trace import TracingModel
from secondlook.llm.types import Capabilities, Message, ModelResponse, Usage
from secondlook.synthesis.llm_client import LLMClientError


def test_priced_model_cost_and_profile():
    inner = FakeChatModel(
        [
            ModelResponse(
                text="ok",
                usage=Usage(input_tokens=1_000_000, output_tokens=2_000_000),
            )
        ]
    )
    profile = ModelProfile(
        name="priced",
        adapter="mock-outline",
        model="mock-outline",
        price_in_per_mtok=3.0,
        price_out_per_mtok=15.0,
    )
    model = PricedModel(inner, profile)
    resp = model.generate([Message.user("hi")])
    assert resp.profile == "priced"
    assert resp.cost_usd == pytest.approx(3.0 + 30.0)


def test_priced_model_none_cost_without_prices():
    inner = FakeChatModel([ModelResponse(text="x", usage=Usage(input_tokens=10, output_tokens=5))])
    profile = ModelProfile(name="free", adapter="mock-outline", model="mock-outline")
    resp = PricedModel(inner, profile).generate([Message.user("q")])
    assert resp.cost_usd is None


def test_fallback_tries_second_on_llm_error():
    second = FakeChatModel([ModelResponse(text="backup")])

    class FailingModel:
        capabilities = Capabilities()

        def generate(self, messages, *, params=None, tools=None):
            raise LLMClientError("down")

    chain = FallbackChatModel([("a", FailingModel()), ("b", second)])
    assert chain.generate([Message.user("x")]).text == "backup"


def test_fallback_reraises_capability_error():
    cap = Capabilities(tools=False)

    class NoTools(FakeChatModel):
        def __init__(self):
            super().__init__([ModelResponse(text="n")], capabilities=cap)

    backup = FakeChatModel([ModelResponse(text="never")])

    chain = FallbackChatModel([("a", NoTools()), ("b", backup)])
    from secondlook.llm.types import ToolSpec

    with pytest.raises(ModelCapabilityError):
        chain.generate(
            [Message.user("x")],
            tools=[ToolSpec(name="t", description="d", parameters={})],
        )
    assert len(backup.calls) == 0


def test_fallback_all_fail_lists_profiles():
    class FailingModel:
        capabilities = Capabilities()

        def generate(self, messages, *, params=None, tools=None):
            raise LLMClientError("nope")

    chain = FallbackChatModel([("p1", FailingModel()), ("p2", FailingModel())])
    with pytest.raises(LLMClientError, match="p1") as exc:
        chain.generate([Message.user("x")])
    assert "p2" in str(exc.value)


def test_fallback_on_prem_capability_requires_all_on_prem():
    on = Capabilities(on_prem=True)
    off = Capabilities(on_prem=False)
    m1 = FakeChatModel([ModelResponse(text="a")], capabilities=on)
    m2 = FakeChatModel([ModelResponse(text="b")], capabilities=off)
    chain = FallbackChatModel([("local", m1), ("cloud", m2)])
    assert chain.capabilities.on_prem is False


def test_get_model_unknown_lists_names():
    profiles = {
        "only": ModelProfile(name="only", adapter="mock-outline", model="mock-outline"),
    }
    with pytest.raises(LLMClientError, match="only"):
        get_model("missing", profiles=profiles)


def test_build_model_mock_outline_is_client_chat_model():
    profile = ModelProfile(name="mock-outline", adapter="mock-outline", model="mock-outline")
    model = build_model(profile)
    assert isinstance(model, PricedModel)
    assert isinstance(model._inner, ClientChatModel)


def test_get_model_mock_terse():
    profiles = {
        "t": ModelProfile(name="t", adapter="mock-terse", model="mock-terse"),
    }
    model = get_model("t", profiles=profiles)
    assert isinstance(model, TracingModel)
    assert isinstance(model._inner, PricedModel)
    text = model.generate([Message.user("What is EGFR?")]).text
    assert text


def test_build_model_openai_compatible_type():
    from secondlook.llm.adapters.openai_compat import OpenAICompatibleChatModel

    profile = ModelProfile(
        name="o",
        adapter="openai_compatible",
        base_url="http://localhost/v1",
        model="m",
    )
    wrapped = build_model(profile)
    assert isinstance(wrapped, PricedModel)
    assert isinstance(wrapped._inner, OpenAICompatibleChatModel)


def test_build_model_anthropic_type():
    from secondlook.llm.adapters.anthropic import AnthropicChatModel

    profile = ModelProfile(name="a", adapter="anthropic", model="claude-sonnet-5")
    wrapped = build_model(profile)
    assert isinstance(wrapped._inner, AnthropicChatModel)


def test_get_model_with_fallback_wraps():
    profiles = {
        "primary": ModelProfile(
            name="primary",
            adapter="mock-outline",
            model="mock-outline",
            fallback=("backup",),
        ),
        "backup": ModelProfile(name="backup", adapter="mock-terse", model="mock-terse"),
    }
    model = get_model("primary", profiles=profiles)
    assert isinstance(model, TracingModel)
    assert isinstance(model._inner, FallbackChatModel)
