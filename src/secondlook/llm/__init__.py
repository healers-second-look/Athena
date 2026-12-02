"""Provider-agnostic chat model layer — types, protocol, adapters, and test doubles."""

from secondlook.llm.base import (
    ChatModel,
    ModelCapabilityError,
    check_request_supported,
)
from secondlook.llm.compat import ClientChatModel, LegacyClientAdapter
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    Role,
    ToolCall,
    ToolSpec,
    Usage,
)
from secondlook.synthesis.llm_client import LLMClientError

__all__ = [
    "Capabilities",
    "ChatModel",
    "ClientChatModel",
    "FakeChatModel",
    "GenerationParams",
    "LegacyClientAdapter",
    "LLMClientError",
    "Message",
    "ModelCapabilityError",
    "ModelResponse",
    "Role",
    "ToolCall",
    "ToolSpec",
    "Usage",
    "check_request_supported",
]
