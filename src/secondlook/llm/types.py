"""Provider-neutral datatypes for multi-turn chat, tools, and generation metadata."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]

_ALLOWED_IMAGE_MEDIA = frozenset({"image/png", "image/jpeg", "image/webp"})


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ImagePart:
    """Raw image bytes for vision-capable chat models."""

    data: bytes
    media_type: str

    def __post_init__(self) -> None:
        if self.media_type not in _ALLOWED_IMAGE_MEDIA:
            raise ValueError(
                f"unsupported image media_type {self.media_type!r}; "
                f"allowed: {sorted(_ALLOWED_IMAGE_MEDIA)}"
            )

    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None
    images: tuple[ImagePart, ...] = ()

    def __post_init__(self) -> None:
        if self.role == "tool" and not self.tool_call_id:
            raise ValueError("tool messages require tool_call_id")
        if self.images and self.role != "user":
            raise ValueError("only user messages may carry images")

    @classmethod
    def system(cls, text: str) -> Message:
        return cls(role="system", content=text)

    @classmethod
    def user(cls, text: str) -> Message:
        return cls(role="user", content=text)

    @classmethod
    def user_with_images(cls, text: str, images: tuple[ImagePart, ...]) -> Message:
        return cls(role="user", content=text, images=images)

    @classmethod
    def assistant(
        cls,
        text: str,
        *,
        tool_calls: tuple[ToolCall, ...] = (),
    ) -> Message:
        return cls(role="assistant", content=text, tool_calls=tool_calls)

    @classmethod
    def tool(cls, result_text: str, tool_call_id: str, name: str) -> Message:
        return cls(role="tool", content=result_text, tool_call_id=tool_call_id, name=name)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class GenerationParams:
    temperature: float | None = None
    max_tokens: int | None = None
    response_schema: dict[str, Any] | None = None
    stop: tuple[str, ...] = ()
    seed: int | None = None

    def __post_init__(self) -> None:
        if self.max_tokens is not None and self.max_tokens <= 0:
            raise ValueError("max_tokens must be greater than 0 when set")
        if self.temperature is not None and not (0 <= self.temperature <= 2):
            raise ValueError("temperature must be between 0 and 2 when set")


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class ModelResponse:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    parsed_json: Any = None
    usage: Usage = field(default_factory=Usage)
    latency_ms: float | None = None
    cost_usd: float | None = None
    model: str | None = None
    profile: str | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class Capabilities:
    tools: bool = False
    json_schema: bool = False
    streaming: bool = False
    context_window: int | None = None
    on_prem: bool = False
    vision: bool = False
