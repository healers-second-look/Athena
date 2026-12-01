"""Validation and helpers for llm.types."""

from __future__ import annotations

import pytest

from secondlook.llm.types import GenerationParams, ImagePart, Message, Usage


def test_message_tool_requires_tool_call_id():
    with pytest.raises(ValueError, match="tool_call_id"):
        Message(role="tool", content="result")


def test_message_tool_helper_sets_fields():
    msg = Message.tool("ok", "call-1", "search")
    assert msg.role == "tool"
    assert msg.tool_call_id == "call-1"
    assert msg.name == "search"


def test_generation_params_max_tokens_must_be_positive():
    with pytest.raises(ValueError, match="max_tokens"):
        GenerationParams(max_tokens=0)


def test_generation_params_temperature_in_range():
    with pytest.raises(ValueError, match="temperature"):
        GenerationParams(temperature=3)


def test_usage_total():
    usage = Usage(input_tokens=10, output_tokens=5)
    assert usage.total == 15


def test_message_classmethod_helpers():
    assert Message.system("s").role == "system"
    assert Message.user("u").role == "user"
    assert Message.assistant("a").role == "assistant"


def test_image_part_sha256_hex():
    data = b"pixels"
    part = ImagePart(data, "image/png")
    assert len(part.sha256()) == 64
