"""OpenAI-compatible audio transcriptions adapter implementing SpeechModel."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import httpx

from secondlook.http_retry import with_retry
from secondlook.llm.speech import Transcript
from secondlook.synthesis.llm_client import LLMClientError

_BODY_EXCERPT_MAX = 300


def _safe_body_excerpt(text: str | None, api_key: str | None) -> str:
    excerpt = (text or "")[:_BODY_EXCERPT_MAX]
    if api_key:
        excerpt = excerpt.replace(api_key, "[REDACTED]")
    return excerpt


def _filename_for_media_type(media_type: str) -> str:
    if media_type == "audio/wav":
        return "audio.wav"
    if media_type == "audio/mpeg":
        return "audio.mp3"
    if media_type == "audio/webm":
        return "audio.webm"
    if media_type == "audio/mp4":
        return "audio.m4a"
    return "audio.bin"


class OpenAICompatibleSpeechModel:
    """POST {base_url}/audio/transcriptions (Whisper-compatible servers)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_s: float = 180.0,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        attempts: int = 3,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._extra_headers = extra_headers or {}
        self._transport = transport
        self._attempts = attempts
        self._sleeper = sleeper
        self._http_client: httpx.Client | None = None

    def _client(self) -> httpx.Client:
        if self._http_client is None:
            if self._transport is not None:
                self._http_client = httpx.Client(transport=self._transport, timeout=self._timeout_s)
            else:
                self._http_client = httpx.Client(timeout=self._timeout_s)
        return self._http_client

    def _headers(self) -> dict[str, str]:
        headers = {**self._extra_headers}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        url = f"{self.base_url}/audio/transcriptions"
        headers = self._headers()
        filename = _filename_for_media_type(media_type)
        files = {"file": (filename, audio, media_type)}
        data: dict[str, str] = {
            "model": self.model,
            "response_format": "json",
        }
        if language is not None:
            data["language"] = language
        if prompt is not None:
            data["prompt"] = prompt

        started = time.perf_counter()

        def attempt() -> dict[str, Any]:
            client = self._client()
            try:
                response = client.post(
                    url,
                    files=files,
                    data=data,
                    headers=headers,
                    timeout=self._timeout_s,
                )
            except httpx.TransportError:
                raise
            if response.status_code >= 400:
                if response.status_code in {429, 500, 502, 503, 504}:
                    response.raise_for_status()
                excerpt = _safe_body_excerpt(response.text, self._api_key)
                raise LLMClientError(
                    f"OpenAI-compatible transcription failed with HTTP "
                    f"{response.status_code}: {excerpt}"
                )
            try:
                payload = response.json()
            except json.JSONDecodeError as exc:
                raise LLMClientError(
                    "OpenAI-compatible transcription response was not valid JSON"
                ) from exc
            if not isinstance(payload, dict):
                raise LLMClientError("OpenAI-compatible transcription response must be an object")
            return payload

        try:
            payload = with_retry(attempt, attempts=self._attempts, sleeper=self._sleeper)
        except httpx.HTTPError as exc:
            raise LLMClientError(f"OpenAI-compatible transcription failed for {url}") from exc

        latency_ms = (time.perf_counter() - started) * 1000.0
        text = str(payload.get("text") or "")
        lang_raw = payload.get("language")
        language_out = str(lang_raw) if lang_raw is not None else language
        duration_raw = payload.get("duration")
        duration_s = float(duration_raw) if duration_raw is not None else None

        return Transcript(
            text=text,
            language=language_out,
            duration_s=duration_s,
            latency_ms=latency_ms,
            model=self.model,
        )
