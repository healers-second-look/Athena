"""Structured tracing for LLM, tool, retrieval, and check spans (no free text)."""

from __future__ import annotations

import contextvars
import dataclasses
import hashlib
import json
import time
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

from secondlook.llm.base import ChatModel
from secondlook.llm.speech import SpeechModel, Transcript
from secondlook.llm.types import GenerationParams, Message, ModelResponse, ToolSpec

SpanKind = Literal["llm", "tool", "retrieval", "check", "agent", "stt", "ingest"]
AttrValue = str | int | float | bool | None
_MAX_ATTR_STR = 200

_current_trace: contextvars.ContextVar[Trace | None] = contextvars.ContextVar(
    "secondlook_trace", default=None
)
_current_span: contextvars.ContextVar[Span | None] = contextvars.ContextVar(
    "secondlook_span", default=None
)
_prompt_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "secondlook_prompt_id", default=None
)


def hash_text(text: str) -> str:
    """Sha256 hex digest (first 16 chars) for content identity without content."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _validate_attributes(attrs: Mapping[str, AttrValue]) -> dict[str, AttrValue]:
    out: dict[str, AttrValue] = {}
    for key, value in attrs.items():
        if isinstance(value, str) and len(value) > _MAX_ATTR_STR:
            raise ValueError(
                f"trace attribute {key!r} string length {len(value)} exceeds {_MAX_ATTR_STR}"
            )
        out[key] = value
    return out


@dataclass
class Span:
    span_id: str
    parent_id: str | None
    trace_id: str
    kind: SpanKind
    name: str
    started_at: str
    duration_ms: float | None = None
    attributes: dict[str, AttrValue] = field(default_factory=dict)
    error: str | None = None


@dataclass
class Trace:
    trace_id: str
    name: str
    spans: list[Span] = field(default_factory=list)


class TraceSink(Protocol):
    def write(self, trace: Trace) -> None: ...


class InMemorySink:
    """Keeps completed traces in memory for tests."""

    def __init__(self) -> None:
        self.traces: list[Trace] = []

    def write(self, trace: Trace) -> None:
        self.traces.append(trace)


class JsonlSink:
    """Append one JSON object per trace line."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def write(self, trace: Trace) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = dataclasses.asdict(trace)
        line = json.dumps(payload, sort_keys=True)
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def current_trace() -> Trace | None:
    return _current_trace.get()


def _messages_sha(messages: Sequence[Message]) -> str:
    from secondlook.llm.cache import _msg_to_dict

    payload = [_msg_to_dict(m) for m in messages]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hash_text(canonical)


@contextmanager
def start_trace(name: str, sink: TraceSink | None = None) -> Iterator[Trace]:
    """Start a trace; flush to sink on exit when sink is provided."""
    trace = Trace(trace_id=uuid.uuid4().hex, name=name)
    token_trace = _current_trace.set(trace)
    token_span = _current_span.set(None)
    try:
        yield trace
    finally:
        _current_span.reset(token_span)
        _current_trace.reset(token_trace)
        if sink is not None:
            sink.write(trace)


@contextmanager
def span(kind: SpanKind, name: str, **attributes: AttrValue) -> Iterator[Span | None]:
    """Record a child span when a trace is active; no-op otherwise."""
    trace = _current_trace.get()
    if trace is None:
        yield None
        return

    parent = _current_span.get()
    started = datetime.now(UTC).isoformat()
    record = Span(
        span_id=uuid.uuid4().hex,
        parent_id=parent.span_id if parent else None,
        trace_id=trace.trace_id,
        kind=kind,
        name=name,
        started_at=started,
        attributes=_validate_attributes(attributes),
    )
    trace.spans.append(record)
    token = _current_span.set(record)
    t0 = time.perf_counter()
    try:
        yield record
    except BaseException as exc:
        record.error = type(exc).__name__
        record.duration_ms = (time.perf_counter() - t0) * 1000.0
        raise
    finally:
        if record.duration_ms is None:
            record.duration_ms = (time.perf_counter() - t0) * 1000.0
        _current_span.reset(token)


def set_attributes(**attrs: AttrValue) -> None:
    """Merge attributes into the current span when one is active."""
    current = _current_span.get()
    if current is None:
        return
    current.attributes.update(_validate_attributes(attrs))


@contextmanager
def using_prompt(prompt_id: str) -> Iterator[None]:
    """Bind prompt_id for the next TracingModel llm span."""
    token = _prompt_id.set(prompt_id)
    try:
        yield
    finally:
        _prompt_id.reset(token)


class TracingModel:
    """Wraps a ChatModel and records an llm span per generate() when tracing is active."""

    def __init__(self, inner: ChatModel, profile_name: str) -> None:
        self._inner = inner
        self._profile_name = profile_name
        self.capabilities = inner.capabilities

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        if _current_trace.get() is None:
            return self._inner.generate(messages, params=params, tools=tools)

        tools_names = ",".join(t.name for t in tools) if tools else ""
        n_images = sum(len(m.images) for m in messages)
        image_bytes = sum(len(img.data) for m in messages for img in m.images)
        attrs: dict[str, AttrValue] = {
            "profile": self._profile_name,
            "n_messages": len(messages),
            "messages_sha": _messages_sha(messages),
            "tools": tools_names,
            "n_images": n_images,
            "image_bytes": image_bytes,
        }
        prompt_id = _prompt_id.get()
        if prompt_id:
            attrs["prompt_id"] = prompt_id

        with span("llm", "generate", **attrs) as active:
            try:
                response = self._inner.generate(messages, params=params, tools=tools)
            except BaseException:
                raise
            if active is not None:
                set_attributes(
                    model=response.model or "",
                    input_tokens=response.usage.input_tokens,
                    output_tokens=response.usage.output_tokens,
                    cost_usd=response.cost_usd if response.cost_usd is not None else 0.0,
                    latency_ms=response.latency_ms if response.latency_ms is not None else 0.0,
                    finish_reason=response.finish_reason or "",
                )
            return response


class TracingSpeechModel:
    """Wraps a SpeechModel and records an stt span per transcribe() when tracing is active."""

    def __init__(self, inner: SpeechModel, profile_name: str) -> None:
        self._inner = inner
        self._profile_name = profile_name

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        if _current_trace.get() is None:
            return self._inner.transcribe(
                audio, media_type=media_type, language=language, prompt=prompt
            )

        attrs: dict[str, AttrValue] = {
            "profile": self._profile_name,
            "audio_bytes": len(audio),
        }
        with span("stt", "transcribe", **attrs) as active:
            try:
                response = self._inner.transcribe(
                    audio, media_type=media_type, language=language, prompt=prompt
                )
            except BaseException:
                raise
            if active is not None:
                set_attributes(
                    duration_s=response.duration_s if response.duration_s is not None else 0.0,
                    latency_ms=response.latency_ms if response.latency_ms is not None else 0.0,
                    cost_usd=response.cost_usd if response.cost_usd is not None else 0.0,
                )
            return response
