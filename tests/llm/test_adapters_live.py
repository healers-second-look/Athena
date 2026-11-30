"""Live smoke tests for LLM provider adapters (deselected by default)."""

from __future__ import annotations

import os

import pytest

from secondlook.llm.adapters import AnthropicChatModel, OpenAICompatibleChatModel
from secondlook.llm.types import Message

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.environ.get("ATHENA_LLM_BASE_URL") or not os.environ.get("ATHENA_LLM_MODEL"),
    reason="ATHENA_LLM_BASE_URL and ATHENA_LLM_MODEL required for OpenAI-compatible smoke test",
)
def test_openai_compat_live_smoke():
    model = OpenAICompatibleChatModel.from_env()
    response = model.generate([Message.user("Reply with exactly: pong")])
    assert response.text
    assert response.latency_ms is not None


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY required for Anthropic smoke test",
)
def test_anthropic_live_smoke():
    model = AnthropicChatModel()
    response = model.generate([Message.user("Reply with exactly: pong")])
    assert response.text
    assert response.latency_ms is not None
