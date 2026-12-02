"""Profile loading, env defaults, and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from secondlook.llm.profiles import (
    ProfileConfigError,
    active_profiles,
    load_profiles,
    profiles_from_env,
)

_EXAMPLE = Path(__file__).resolve().parents[2] / "src/secondlook/llm/profiles.example.yaml"


def test_example_yaml_loads():
    profiles = load_profiles(_EXAMPLE)
    assert "local-qwen" in profiles
    assert profiles["local-qwen"].capabilities.on_prem is True
    assert profiles["claude"].fallback == ("local-qwen",)


def test_unknown_adapter(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  x:\n    adapter: unknown-vendor\n    model: m\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="unknown adapter"):
        load_profiles(path)


def test_openai_missing_base_url(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  x:\n    adapter: openai_compatible\n    model: m\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="requires base_url"):
        load_profiles(path)


def test_literal_secret_key_rejected(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  x:\n    adapter: anthropic\n    model: m\n    api_key: sk-secret\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="forbidden key"):
        load_profiles(path)


def test_unknown_fallback(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  a:\n    adapter: anthropic\n    model: m\n    fallback: [missing]\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="unknown profile"):
        load_profiles(path)


def test_fallback_cycle(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n  a:\n    adapter: anthropic\n    model: m\n    fallback: [b]\n"
        "  b:\n    adapter: anthropic\n    model: m\n    fallback: [a]\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="cycle"):
        load_profiles(path)


def test_on_prem_to_cloud_fallback_rejected(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "profiles:\n"
        "  local:\n"
        "    adapter: openai_compatible\n"
        "    base_url: http://localhost/v1\n"
        "    model: m\n"
        "    capabilities: {on_prem: true}\n"
        "    fallback: [cloud]\n"
        "  cloud:\n"
        "    adapter: anthropic\n"
        "    model: m\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="allow_offprem_fallback"):
        load_profiles(path)


def test_on_prem_to_cloud_allowed_with_flag(tmp_path):
    path = tmp_path / "ok.yaml"
    path.write_text(
        "profiles:\n"
        "  local:\n"
        "    adapter: openai_compatible\n"
        "    base_url: http://localhost/v1\n"
        "    model: m\n"
        "    capabilities: {on_prem: true}\n"
        "    allow_offprem_fallback: true\n"
        "    fallback: [cloud]\n"
        "  cloud:\n"
        "    adapter: anthropic\n"
        "    model: m\n",
        encoding="utf-8",
    )
    load_profiles(path)


def test_profiles_from_env_mocks_always(monkeypatch):
    monkeypatch.delenv("ATHENA_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("ATHENA_LLM_MODEL", raising=False)
    profiles = profiles_from_env()
    assert "mock-outline" in profiles
    assert "mock-terse" in profiles
    assert "openai-compatible" not in profiles


def test_profiles_from_env_openai_when_configured(monkeypatch):
    monkeypatch.setenv("ATHENA_LLM_BASE_URL", "http://localhost:8000/v1")
    monkeypatch.setenv("ATHENA_LLM_MODEL", "qwen")
    profiles = profiles_from_env()
    assert "openai-compatible" in profiles
    assert profiles["openai-compatible"].base_url == "http://localhost:8000/v1"


def test_active_profiles_overlay(monkeypatch, tmp_path):
    monkeypatch.delenv("ATHENA_MODEL_PROFILES", raising=False)
    base = profiles_from_env()
    path = tmp_path / "p.yaml"
    path.write_text(
        "profiles:\n  custom:\n    adapter: mock-outline\n    model: mock-outline\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ATHENA_MODEL_PROFILES", str(path))
    merged = active_profiles()
    assert merged["mock-outline"].adapter == base["mock-outline"].adapter
    assert "custom" in merged


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://localhost:11434/v1", True),
        ("http://127.0.0.1:8000/v1", True),
        ("http://10.2.3.4:8000/v1", True),
        ("http://192.168.1.20/v1", True),
        ("http://gpu-box.internal:8000/v1", True),
        ("https://openrouter.ai/api/v1", False),
        ("https://api.groq.com/openai/v1", False),
        ("https://8.8.8.8/v1", False),
    ],
)
def test_is_local_endpoint(url, expected):
    from secondlook.llm.profiles import is_local_endpoint

    assert is_local_endpoint(url) is expected


def test_env_cloud_endpoint_is_not_on_prem(monkeypatch):
    """The last recorded eval ran through OpenRouter via these env vars; that
    must never be treated as on-prem."""
    from secondlook.llm.profiles import profiles_from_env

    monkeypatch.setenv("ATHENA_LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("ATHENA_LLM_MODEL", "some/model")
    monkeypatch.delenv("ATHENA_LLM_ON_PREM", raising=False)
    assert profiles_from_env()["openai-compatible"].capabilities.on_prem is False
    monkeypatch.setenv("ATHENA_LLM_BASE_URL", "http://localhost:8000/v1")
    assert profiles_from_env()["openai-compatible"].capabilities.on_prem is True
    monkeypatch.setenv("ATHENA_LLM_ON_PREM", "false")
    assert profiles_from_env()["openai-compatible"].capabilities.on_prem is False
