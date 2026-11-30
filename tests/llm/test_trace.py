"""Tracing spans, sinks, and TracingModel."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from secondlook.llm.profiles import ModelProfile
from secondlook.llm.registry import PricedModel, get_model
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.trace import (
    InMemorySink,
    JsonlSink,
    TracingModel,
    hash_text,
    span,
    start_trace,
)
from secondlook.llm.types import Message, ModelResponse, Usage
from secondlook.synthesis.llm_client import LLMClientError


def test_span_noop_without_active_trace():
    with span("tool", "noop", x=1):
        pass


def test_nested_spans_parent_and_trace_ids():
    sink = InMemorySink()
    with start_trace("root", sink=sink):
        with span("agent", "outer", step=1):
            with span("tool", "inner", step=2):
                pass
    trace = sink.traces[0]
    assert len(trace.spans) == 2
    outer, inner = trace.spans
    assert outer.parent_id is None
    assert inner.parent_id == outer.span_id
    assert outer.trace_id == trace.trace_id == inner.trace_id
    assert outer.duration_ms is not None
    assert inner.duration_ms is not None


def test_long_string_attribute_rejected():
    with start_trace("t"):
        with pytest.raises(ValueError, match="exceeds"):
            with span("check", "x", note="x" * 201):
                pass


def test_jsonl_sink_round_trip(tmp_path: Path):
    path = tmp_path / "traces.jsonl"
    sink = JsonlSink(path)
    with start_trace("one", sink=sink):
        with span("retrieval", "r", k=3):
            pass
    line = path.read_text(encoding="utf-8").strip()
    payload = json.loads(line)
    assert payload["name"] == "one"
    assert len(payload["spans"]) == 1


def test_hash_text_truncates_hex():
    assert len(hash_text("hello")) == 16


def test_tracing_model_records_llm_span_without_message_text():
    sink = InMemorySink()
    secret = "PHI-heavy message body must not appear in trace"
    inner = FakeChatModel(
        [
            ModelResponse(
                text="ok",
                usage=Usage(input_tokens=11, output_tokens=7),
                latency_ms=12.5,
                cost_usd=0.002,
                model="fake-model",
                finish_reason="stop",
            )
        ]
    )
    profile = ModelProfile(
        name="traced",
        adapter="mock-outline",
        model="mock-outline",
        price_in_per_mtok=1.0,
        price_out_per_mtok=1.0,
    )
    model = TracingModel(PricedModel(inner, profile), "traced")
    with start_trace("chat", sink=sink):
        model.generate([Message.user(secret)])
    blob = json.dumps(dataclasses.asdict(sink.traces[0]))
    assert secret not in blob
    llm = [s for s in sink.traces[0].spans if s.kind == "llm"][0]
    assert llm.attributes["profile"] == "traced"
    assert llm.attributes["input_tokens"] == 11
    assert llm.attributes["output_tokens"] == 7
    assert llm.attributes["messages_sha"]
    assert llm.attributes["cost_usd"] == pytest.approx(18e-6)


def test_tracing_model_records_error_and_reraises():
    sink = InMemorySink()

    class Boom(FakeChatModel):
        def generate(self, messages, *, params=None, tools=None):
            raise LLMClientError("down")

    profile = ModelProfile(name="p", adapter="mock-outline", model="mock-outline")
    model = TracingModel(PricedModel(Boom([]), profile), "p")
    with start_trace("fail", sink=sink):
        with pytest.raises(LLMClientError):
            model.generate([Message.user("x")])
    llm = sink.traces[0].spans[0]
    assert llm.error == "LLMClientError"


def test_get_model_wraps_tracing_when_trace_active(tmp_path: Path):
    profiles = {
        "t": ModelProfile(name="t", adapter="mock-outline", model="mock-outline"),
    }
    sink = InMemorySink()
    model = get_model("t", profiles=profiles)
    with start_trace("offline", sink=sink):
        model.generate([Message.user("hi")])
    assert any(s.kind == "llm" for s in sink.traces[0].spans)
