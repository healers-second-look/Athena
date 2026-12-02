"""Provider-neutral speech-to-text types and SpeechModel protocol."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Transcript:
    """Result of speech-to-text transcription."""

    text: str
    language: str | None = None
    duration_s: float | None = None
    latency_ms: float | None = None
    cost_usd: float | None = None
    profile: str | None = None
    model: str | None = None


@runtime_checkable
class SpeechModel(Protocol):
    """Transcribe audio bytes to text."""

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript: ...
