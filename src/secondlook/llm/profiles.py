"""Named model profiles, YAML loading, and env-backed defaults."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml

from secondlook.llm.types import Capabilities
from secondlook.synthesis.llm_client import DEFAULT_ANTHROPIC_MODEL

ProfileKind = Literal["chat", "speech"]

KNOWN_ADAPTERS = frozenset({"openai_compatible", "anthropic", "mock-outline", "mock-terse"})
_FORBIDDEN_SECRET_KEYS = frozenset({"api_key", "key", "token", "password"})
_BUILTIN_PROFILE_IDS = frozenset({"mock-outline", "mock-terse", "anthropic", "openai-compatible"})


class ProfileConfigError(ValueError):
    """Invalid model profile configuration."""


@dataclass(frozen=True)
class ModelProfile:
    name: str
    adapter: str
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    capabilities: Capabilities = field(default_factory=Capabilities)
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None
    price_per_minute: float | None = None
    kind: ProfileKind = "chat"
    fallback: tuple[str, ...] = ()
    allow_offprem_fallback: bool = False
    timeout_s: float | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)


def _capabilities_from_mapping(raw: dict[str, Any] | None) -> Capabilities:
    if not raw:
        return Capabilities()
    return Capabilities(
        tools=bool(raw.get("tools", False)),
        json_schema=bool(raw.get("json_schema", False)),
        streaming=bool(raw.get("streaming", False)),
        context_window=raw.get("context_window"),
        on_prem=bool(raw.get("on_prem", False)),
        vision=bool(raw.get("vision", False)),
    )


def _check_forbidden_keys(mapping: dict[str, Any], profile_name: str) -> None:
    for key in mapping:
        if key in _FORBIDDEN_SECRET_KEYS:
            raise ProfileConfigError(
                f"profile {profile_name!r}: forbidden key {key!r}; "
                "use api_key_env for environment variable names only"
            )


def _parse_profile(name: str, raw: dict[str, Any]) -> ModelProfile:
    _check_forbidden_keys(raw, name)
    adapter = raw.get("adapter")
    if adapter not in KNOWN_ADAPTERS:
        raise ProfileConfigError(
            f"profile {name!r}: unknown adapter {adapter!r}; known: {sorted(KNOWN_ADAPTERS)}"
        )
    kind_raw = raw.get("kind", "chat")
    if kind_raw not in {"chat", "speech"}:
        raise ProfileConfigError(
            f"profile {name!r}: kind must be 'chat' or 'speech', got {kind_raw!r}"
        )
    kind: ProfileKind = kind_raw
    if kind == "speech" and adapter != "openai_compatible":
        raise ProfileConfigError(
            f"profile {name!r}: speech profiles require adapter openai_compatible"
        )
    if adapter == "openai_compatible":
        if not raw.get("base_url") or not raw.get("model"):
            raise ProfileConfigError(
                f"profile {name!r}: openai_compatible requires base_url and model"
            )
    extra_headers = raw.get("extra_headers") or {}
    if not isinstance(extra_headers, dict):
        raise ProfileConfigError(f"profile {name!r}: extra_headers must be a mapping")
    fallback_raw = raw.get("fallback") or []
    if not isinstance(fallback_raw, list):
        raise ProfileConfigError(f"profile {name!r}: fallback must be a list")
    fallback = tuple(str(x) for x in fallback_raw)
    return ModelProfile(
        name=name,
        adapter=adapter,
        model=raw.get("model"),
        base_url=raw.get("base_url"),
        api_key_env=raw.get("api_key_env"),
        capabilities=_capabilities_from_mapping(raw.get("capabilities")),
        price_in_per_mtok=raw.get("price_in_per_mtok"),
        price_out_per_mtok=raw.get("price_out_per_mtok"),
        price_per_minute=raw.get("price_per_minute"),
        kind=kind,
        fallback=fallback,
        allow_offprem_fallback=bool(raw.get("allow_offprem_fallback", False)),
        timeout_s=raw.get("timeout_s"),
        extra_headers={str(k): str(v) for k, v in extra_headers.items()},
    )


def _detect_fallback_cycles(profiles: dict[str, ModelProfile]) -> None:
    for root_name, profile in profiles.items():
        for fb in profile.fallback:
            if fb not in profiles:
                raise ProfileConfigError(
                    f"profile {root_name!r}: fallback references unknown profile {fb!r}"
                )

        def walk(root: str, start: str, seen: set[str]) -> None:
            if start in seen:
                raise ProfileConfigError(f"profile {root!r}: fallback cycle involving {start!r}")
            profile_at = profiles[start]
            if not profile_at.fallback:
                return
            seen.add(start)
            for nxt in profile_at.fallback:
                walk(root, nxt, set(seen))

        for fb in profile.fallback:
            walk(root_name, fb, {root_name})


def _check_on_prem_fallbacks(profiles: dict[str, ModelProfile]) -> None:
    for name, profile in profiles.items():
        if not profile.capabilities.on_prem:
            continue
        if profile.allow_offprem_fallback:
            continue
        visited: set[str] = set()
        queue = list(profile.fallback)
        while queue:
            current = queue.pop()
            if current in visited:
                continue
            visited.add(current)
            target = profiles.get(current)
            if target is None:
                continue
            if not target.capabilities.on_prem:
                raise ProfileConfigError(
                    f"profile {name!r}: on_prem profile cannot fall back to off-prem "
                    f"profile {current!r} without allow_offprem_fallback"
                )
            queue.extend(target.fallback)


def validate_profiles(profiles: dict[str, ModelProfile]) -> None:
    """Validate cross-profile constraints after parsing."""
    _detect_fallback_cycles(profiles)
    _check_on_prem_fallbacks(profiles)


def load_profiles(path: str | Path) -> dict[str, ModelProfile]:
    """Load and validate profiles from a YAML file."""
    file_path = Path(path)
    data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ProfileConfigError(f"{file_path}: root must be a mapping")
    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, dict):
        raise ProfileConfigError(f"{file_path}: missing or invalid 'profiles' mapping")
    profiles = {str(name): _parse_profile(str(name), raw) for name, raw in raw_profiles.items()}
    validate_profiles(profiles)
    return profiles


def is_local_endpoint(url: str) -> bool:
    """True when `url` points at this machine or a private network.

    Decides whether an env-configured OpenAI-compatible endpoint counts as
    on-prem. A hosted gateway (OpenRouter, Groq, a cloud vLLM) must never be
    treated as on-prem, or routing could send patient data off-site.
    """
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def _env_endpoint_on_prem(base_url: str) -> bool:
    """ATHENA_LLM_ON_PREM=true/false overrides the URL-based decision."""
    override = (os.environ.get("ATHENA_LLM_ON_PREM") or "").strip().lower()
    if override in {"1", "true", "yes"}:
        return True
    if override in {"0", "false", "no"}:
        return False
    return is_local_endpoint(base_url)


def profiles_from_env() -> dict[str, ModelProfile]:
    """Back-compat profile set mirroring today's env-driven model ids."""
    out: dict[str, ModelProfile] = {
        "mock-outline": ModelProfile(
            name="mock-outline",
            adapter="mock-outline",
            model="mock-outline",
            capabilities=Capabilities(on_prem=True),
        ),
        "mock-terse": ModelProfile(
            name="mock-terse",
            adapter="mock-terse",
            model="mock-terse",
            capabilities=Capabilities(on_prem=True),
        ),
        "anthropic": ModelProfile(
            name="anthropic",
            adapter="anthropic",
            model=os.environ.get("ATHENA_LLM_MODEL") or DEFAULT_ANTHROPIC_MODEL,
            api_key_env="ANTHROPIC_API_KEY",
            capabilities=Capabilities(tools=True, json_schema=True),
        ),
    }
    base_url = os.environ.get("ATHENA_LLM_BASE_URL")
    model = os.environ.get("ATHENA_LLM_MODEL")
    if base_url and model:
        api_key_env: str | None
        if os.environ.get("ATHENA_LLM_API_KEY"):
            api_key_env = "ATHENA_LLM_API_KEY"
        elif os.environ.get("OPENAI_API_KEY"):
            api_key_env = "OPENAI_API_KEY"
        else:
            api_key_env = "ATHENA_LLM_API_KEY"
        out["openai-compatible"] = ModelProfile(
            name="openai-compatible",
            adapter="openai_compatible",
            model=model,
            base_url=base_url.rstrip("/"),
            api_key_env=api_key_env,
            capabilities=Capabilities(
                tools=True, json_schema=True, on_prem=_env_endpoint_on_prem(base_url)
            ),
        )
    return out


def file_profile_names() -> set[str]:
    """Profile names defined only in the YAML file (not env overlay)."""
    path = os.environ.get("ATHENA_MODEL_PROFILES")
    if not path:
        return set()
    return set(load_profiles(path).keys())


def profile_file_only_names() -> set[str]:
    """Names from the YAML file that are not one of the four built-in ids."""
    return file_profile_names() - _BUILTIN_PROFILE_IDS


def active_profiles() -> dict[str, ModelProfile]:
    """Env defaults overlaid with ATHENA_MODEL_PROFILES when set."""
    merged = profiles_from_env()
    path = os.environ.get("ATHENA_MODEL_PROFILES")
    if path:
        file_profiles = load_profiles(path)
        merged = {**merged, **file_profiles}
    return merged


def assert_on_prem_chain_allowed(profile: ModelProfile, profiles: dict[str, ModelProfile]) -> None:
    """Defence-in-depth guard for get_model at runtime."""
    if not profile.capabilities.on_prem or profile.allow_offprem_fallback:
        return
    visited: set[str] = set()
    queue = list(profile.fallback)
    while queue:
        current = queue.pop()
        if current in visited:
            continue
        visited.add(current)
        target = profiles.get(current)
        if target is None:
            continue
        if not target.capabilities.on_prem:
            raise ProfileConfigError(
                f"profile {profile.name!r}: on_prem profile cannot use off-prem "
                f"fallback {current!r} without allow_offprem_fallback"
            )
        queue.extend(target.fallback)
