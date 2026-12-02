"""Vision image parts, adapters, cache, and tracing."""

from __future__ import annotations

import base64
import dataclasses
import json

import httpx
import pytest

from secondlook.llm.adapters import AnthropicChatModel, OpenAICompatibleChatModel
from secondlook.llm.base import ModelCapabilityError
from secondlook.llm.cache import cache_key
from secondlook.llm.profiles import ModelProfile
from secondlook.llm.registry import PricedModel
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.trace import InMemorySink, TracingModel, start_trace
from secondlook.llm.types import Capabilities, ImagePart, Message, ModelResponse, Usage

_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
_DISTINCT_B64 = base64.standard_b64encode(_PNG).decode("ascii")


def test_image_part_validates_media_type():
    with pytest.raises(ValueError, match="media_type"):
        ImagePart(data=b"x", media_type="image/gif")


def test_non_user_message_rejects_images():
    with pytest.raises(ValueError, match="only user"):
        Message(role="assistant", content="hi", images=(ImagePart(_PNG, "image/png"),))


def test_user_with_images_helper():
    img = ImagePart(_PNG, "image/png")
    msg = Message.user_with_images("describe", (img,))
    assert msg.images == (img,)


def test_fake_chat_model_vision_capability():
    img = ImagePart(_PNG, "image/png")
    fake = FakeChatModel([ModelResponse(text="ok")], capabilities=Capabilities())
    with pytest.raises(ModelCapabilityError, match="vision"):
        fake.generate([Message.user_with_images("see", (img,))])


def test_openai_compat_image_message_body():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "vision-model",
        capabilities=Capabilities(vision=True),
        transport=httpx.MockTransport(handler),
    )
    msg = Message.user_with_images("page", (ImagePart(_PNG, "image/png"),))
    model.generate([msg])
    user_msg = captured["body"]["messages"][0]
    assert user_msg["role"] == "user"
    assert user_msg["content"][0] == {"type": "text", "text": "page"}
    url = user_msg["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert _DISTINCT_B64 in url


def test_openai_compat_text_only_body_unchanged():
    """Text-only request JSON matches pre-vision shape (single string content)."""

    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
        )

    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(handler),
    )
    model.generate([Message.user("plain")])
    assert captured["body"] == {
        "model": "m",
        "messages": [{"role": "user", "content": "plain"}],
    }


def test_openai_compat_vision_required():
    model = OpenAICompatibleChatModel(
        "https://example.com/v1",
        "m",
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})
        ),
    )
    with pytest.raises(ModelCapabilityError, match="vision"):
        model.generate([Message.user_with_images("x", (ImagePart(_PNG, "image/png"),))])


def test_anthropic_image_blocks():
    from dataclasses import dataclass
    from typing import Any

    @dataclass
    class _FakeUsage:
        input_tokens: int
        output_tokens: int

    class _FakeClient:
        last_kwargs: dict[str, Any] | None = None

        @property
        def messages(self) -> _FakeClient:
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
                content=[{"type": "text", "text": "ok"}],
                stop_reason="end_turn",
                usage=_FakeUsage(1, 2),
                model="claude",
            )

    fake = _FakeClient()
    model = AnthropicChatModel("claude-test", client=fake, capabilities=Capabilities(vision=True))
    msg = Message.user_with_images("read", (ImagePart(_PNG, "image/png"),))
    model.generate([msg])
    blocks = fake.last_kwargs["messages"][0]["content"]
    assert blocks[0]["type"] == "image"
    assert blocks[0]["source"]["media_type"] == "image/png"
    assert blocks[0]["source"]["data"] == _DISTINCT_B64
    assert blocks[1] == {"type": "text", "text": "read"}


def test_cache_key_text_only_stable():
    m = [Message.user("u")]
    k = cache_key("p", m, None, None)
    k2 = cache_key("p", [Message(role="user", content="u")], None, None)
    assert k == k2


def test_cache_key_includes_image_hash():
    img_a = ImagePart(_PNG, "image/png")
    img_b = ImagePart(b"other-bytes", "image/png")
    k1 = cache_key("p", [Message.user_with_images("x", (img_a,))], None, None)
    k2 = cache_key("p", [Message.user_with_images("x", (img_b,))], None, None)
    assert k1 != k2


def test_trace_records_image_counts_not_payload():
    sink = InMemorySink()
    inner = FakeChatModel(
        [ModelResponse(text="ok", usage=Usage(input_tokens=1, output_tokens=1))],
        capabilities=Capabilities(vision=True),
    )
    profile = ModelProfile(name="v", adapter="mock-outline", model="v")
    model = TracingModel(PricedModel(inner, profile), "v")
    with start_trace("vision", sink=sink):
        model.generate([Message.user_with_images("doc", (ImagePart(_PNG, "image/png"),))])
    blob = json.dumps(dataclasses.asdict(sink.traces[0]))
    assert _DISTINCT_B64 not in blob
    llm = [s for s in sink.traces[0].spans if s.kind == "llm"][0]
    assert llm.attributes["n_images"] == 1
    assert llm.attributes["image_bytes"] == len(_PNG)
