"""Speech profiles, adapters, registry, and routing."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import httpx
import pytest
import yaml

from secondlook.llm.adapters.openai_speech import OpenAICompatibleSpeechModel
from secondlook.llm.profiles import ModelProfile, ProfileConfigError, load_profiles
from secondlook.llm.registry import (
    FallbackSpeechModel,
    PricedSpeechModel,
    get_model,
    get_speech_model,
)
from secondlook.llm.routing import TASKS, get_speech_model_for_task
from secondlook.llm.speech import Transcript
from secondlook.llm.testing import FakeSpeechModel
from secondlook.llm.trace import InMemorySink, TracingSpeechModel, start_trace
from secondlook.llm.types import Capabilities
from secondlook.synthesis.llm_client import LLMClientError

_AUDIO = b"RIFF" + b"\x00" * 100
_SECRET = "doctor said fix the diagnosis"


def test_speech_profile_yaml_kind():
    path = Path(__file__).resolve().parents[2] / "src/secondlook/llm/profiles.example.yaml"
    profiles = load_profiles(path)
    whisper = profiles["local-whisper"]
    assert whisper.kind == "speech"
    assert whisper.price_per_minute == 0


def test_speech_on_prem_cannot_fallback_off_prem(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n"
        "  local-stt:\n"
        "    kind: speech\n"
        "    adapter: openai_compatible\n"
        "    base_url: http://127.0.0.1:8080/v1\n"
        "    model: whisper-1\n"
        "    capabilities:\n"
        "      on_prem: true\n"
        "    fallback: [cloud-stt]\n"
        "  cloud-stt:\n"
        "    kind: speech\n"
        "    adapter: openai_compatible\n"
        "    base_url: https://api.openai.com/v1\n"
        "    model: whisper-1\n"
        "    capabilities:\n"
        "      on_prem: false\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="on_prem"):
        load_profiles(path)


def test_speech_profile_requires_openai_adapter(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  s:\n    kind: speech\n    adapter: anthropic\n    model: m\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="openai_compatible"):
        load_profiles(path)


def test_get_model_rejects_speech_profile():
    profile = ModelProfile(
        name="stt",
        kind="speech",
        adapter="openai_compatible",
        model="whisper-1",
        base_url="http://localhost/v1",
    )
    with pytest.raises(ProfileConfigError, match="speech profile"):
        get_model("stt", profiles={"stt": profile})


def test_get_speech_model_rejects_chat_profile():
    profile = ModelProfile(name="chat", adapter="mock-outline", model="m")
    with pytest.raises(ProfileConfigError, match="not a speech"):
        get_speech_model("chat", profiles={"chat": profile})


def test_openai_speech_multipart_request():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["content"] = request.content.decode("latin-1", errors="replace")
        return httpx.Response(
            200,
            json={"text": _SECRET, "language": "en", "duration": 12.0},
        )

    model = OpenAICompatibleSpeechModel(
        "https://example.com/v1",
        "whisper-1",
        transport=httpx.MockTransport(handler),
    )
    transcript = model.transcribe(_AUDIO, media_type="audio/wav", language="en", prompt="medical")
    assert transcript.text == _SECRET
    assert transcript.duration_s == 12.0
    body = captured["content"]
    assert 'name="model"' in body
    assert "whisper-1" in body
    assert 'name="response_format"' in body
    assert "json" in body
    assert 'name="language"' in body
    assert 'name="prompt"' in body
    assert 'name="file"' in body


def test_openai_speech_http_error_maps_to_llm_client_error():
    model = OpenAICompatibleSpeechModel(
        "https://example.com/v1",
        "whisper-1",
        transport=httpx.MockTransport(lambda _r: httpx.Response(400, text="bad")),
    )
    with pytest.raises(LLMClientError, match="HTTP 400"):
        model.transcribe(_AUDIO, media_type="audio/wav")


def test_priced_speech_model_cost_and_trace_privacy():
    inner = FakeSpeechModel(
        [
            Transcript(text=_SECRET, duration_s=60.0, latency_ms=50.0, model="whisper-1"),
            Transcript(text=_SECRET, duration_s=60.0, latency_ms=50.0, model="whisper-1"),
        ]
    )
    profile = ModelProfile(
        name="priced-stt",
        kind="speech",
        adapter="openai_compatible",
        model="whisper-1",
        base_url="http://127.0.0.1/v1",
        price_per_minute=0.006,
        capabilities=Capabilities(on_prem=True),
    )
    priced = PricedSpeechModel(inner, profile)
    out = priced.transcribe(_AUDIO, media_type="audio/wav")
    assert out.cost_usd == pytest.approx(0.006)
    assert out.profile == "priced-stt"

    sink = InMemorySink()
    traced = TracingSpeechModel(priced, "priced-stt")
    with start_trace("stt", sink=sink):
        traced.transcribe(_AUDIO, media_type="audio/wav")
    blob = json.dumps(dataclasses.asdict(sink.traces[0]))
    assert _SECRET not in blob
    stt_span = [s for s in sink.traces[0].spans if s.kind == "stt"][0]
    assert stt_span.attributes["audio_bytes"] == len(_AUDIO)


def test_fake_speech_model_records_no_audio_bytes():
    fake = FakeSpeechModel([Transcript(text="hello")])
    fake.transcribe(_AUDIO, media_type="audio/wav")
    assert fake.calls[0]["audio_len"] == len(_AUDIO)
    assert "audio_sha256" in fake.calls[0]
    assert _AUDIO not in fake.calls[0].values()


def test_speech_fallback_on_error():
    backup = FakeSpeechModel([Transcript(text="backup")])

    class FailOnce:
        def transcribe(self, audio: bytes, *, media_type: str, language=None, prompt=None):
            raise LLMClientError("down")

    chain = FallbackSpeechModel([("a", FailOnce()), ("b", backup)])
    assert chain.transcribe(_AUDIO, media_type="audio/wav").text == "backup"


def test_new_routing_tasks_default_on_prem():
    assert {"intake_vision", "stt", "review_edit"}.issubset(set(TASKS))


def test_get_speech_model_for_task(tmp_path, monkeypatch):
    profiles = {
        "whisper-a": ModelProfile(
            name="whisper-a",
            kind="speech",
            adapter="openai_compatible",
            model="whisper-1",
            base_url="http://127.0.0.1:9000/v1",
            capabilities=__import__("secondlook.llm.types", fromlist=["Capabilities"]).Capabilities(
                on_prem=True
            ),
        ),
    }
    routes = {
        "generated_at": "2026-01-01",
        "source_run_ids": [],
        "policy": {"tasks": {"stt": {"on_prem_required": True}}},
        "tasks": {"stt": {"primary": "whisper-a", "fallbacks": []}},
    }
    path = tmp_path / "routes.yaml"
    path.write_text(yaml.safe_dump(routes), encoding="utf-8")

    import secondlook.llm.routing as routing_mod

    fake = FakeSpeechModel([Transcript(text="ok")])
    monkeypatch.setattr(routing_mod, "build_speech_model", lambda _profile: fake)
    model = get_speech_model_for_task("stt", routes_path=path, profiles=profiles)
    assert model.transcribe(_AUDIO, media_type="audio/wav").text == "ok"


def test_get_speech_model_for_task_missing_route(tmp_path):
    path = tmp_path / "routes.yaml"
    path.write_text("tasks: {}\n", encoding="utf-8")
    with pytest.raises(LLMClientError, match="no route"):
        get_speech_model_for_task("stt", routes_path=path, profiles={})
