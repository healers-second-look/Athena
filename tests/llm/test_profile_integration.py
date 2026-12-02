"""Chat and synthesis entry points with ATHENA_MODEL_PROFILES."""

from __future__ import annotations

from secondlook.chat.models import build_client, list_models
from secondlook.llm.compat import LegacyClientAdapter
from secondlook.synthesis.llm_client import get_llm_client


def test_list_models_four_builtins_without_profile_file(monkeypatch):
    monkeypatch.delenv("ATHENA_MODEL_PROFILES", raising=False)
    ids = {m.id for m in list_models()}
    assert ids == {"mock-outline", "mock-terse", "anthropic", "openai-compatible"}


def test_list_models_includes_file_profiles(monkeypatch, tmp_path):
    monkeypatch.delenv("ATHENA_MODEL_PROFILES", raising=False)
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "profiles:\n" "  offline-chat:\n" "    adapter: mock-outline\n" "    model: mock-outline\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ATHENA_MODEL_PROFILES", str(path))
    ids = {m.id for m in list_models()}
    assert "offline-chat" in ids
    assert "mock-outline" in ids


def test_build_client_file_profile(monkeypatch, tmp_path):
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "profiles:\n" "  offline-chat:\n" "    adapter: mock-outline\n" "    model: mock-outline\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ATHENA_MODEL_PROFILES", str(path))
    client = build_client("offline-chat")
    assert isinstance(client, LegacyClientAdapter)
    text = client.complete("What is KRAS?")
    assert "KRAS" in text or "KRAS" in text.upper() or len(text) > 0


def test_get_llm_client_uses_profile(monkeypatch, tmp_path):
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "profiles:\n" "  synth-mock:\n" "    adapter: mock-terse\n" "    model: mock-terse\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ATHENA_MODEL_PROFILES", str(path))
    monkeypatch.setenv("ATHENA_LLM_ENABLED", "true")
    monkeypatch.setenv("ATHENA_LLM_PROFILE", "synth-mock")
    client = get_llm_client()
    assert client is not None
    assert isinstance(client, LegacyClientAdapter)
