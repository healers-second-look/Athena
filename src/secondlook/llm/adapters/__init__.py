"""Provider adapters implementing ChatModel."""

from secondlook.llm.adapters.anthropic import AnthropicChatModel
from secondlook.llm.adapters.openai_compat import OpenAICompatibleChatModel

__all__ = ["AnthropicChatModel", "OpenAICompatibleChatModel"]
