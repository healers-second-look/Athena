"""Build ChatModel instances from ModelProfile definitions."""

from __future__ import annotations

import os
from collections.abc import Sequence

from secondlook.llm.adapters.anthropic import AnthropicChatModel
from secondlook.llm.adapters.openai_compat import OpenAICompatibleChatModel
from secondlook.llm.adapters.openai_speech import OpenAICompatibleSpeechModel
from secondlook.llm.base import ChatModel, ModelCapabilityError
from secondlook.llm.cache import CachedModel, ResponseCache
from secondlook.llm.compat import ClientChatModel
from secondlook.llm.profiles import (
    ModelProfile,
    ProfileConfigError,
    active_profiles,
    assert_on_prem_chain_allowed,
)
from secondlook.llm.speech import SpeechModel, Transcript
from secondlook.llm.trace import TracingModel, TracingSpeechModel
from secondlook.llm.types import (
    Capabilities,
    GenerationParams,
    Message,
    ModelResponse,
    ToolSpec,
    Usage,
)
from secondlook.synthesis.llm_client import LLMClientError


def _api_key_for_profile(profile: ModelProfile) -> str | None:
    if not profile.api_key_env:
        return None
    return os.environ.get(profile.api_key_env)


def _ensure_chat_profile(profile: ModelProfile) -> None:
    if profile.kind == "speech":
        raise ProfileConfigError(
            f"profile {profile.name!r} is a speech profile; use get_speech_model instead"
        )


def _ensure_speech_profile(profile: ModelProfile) -> None:
    if profile.kind != "speech":
        raise ProfileConfigError(
            f"profile {profile.name!r} is not a speech profile; use get_model instead"
        )


def build_model(profile: ModelProfile) -> ChatModel:
    """Instantiate the adapter for a single profile, wrapped in PricedModel."""
    _ensure_chat_profile(profile)
    from secondlook.chat.models import MockOutlineClient, MockTerseClient

    inner: ChatModel
    if profile.adapter == "mock-outline":
        inner = ClientChatModel(
            MockOutlineClient(),
            capabilities=profile.capabilities,
            model=profile.model or "mock-outline",
        )
    elif profile.adapter == "mock-terse":
        inner = ClientChatModel(
            MockTerseClient(),
            capabilities=profile.capabilities,
            model=profile.model or "mock-terse",
        )
    elif profile.adapter == "anthropic":
        inner = AnthropicChatModel(
            model=profile.model or "",
            api_key=_api_key_for_profile(profile),
            capabilities=profile.capabilities,
        )
    elif profile.adapter == "openai_compatible":
        inner = OpenAICompatibleChatModel(
            base_url=profile.base_url or "",
            model=profile.model or "",
            api_key=_api_key_for_profile(profile),
            capabilities=profile.capabilities,
            timeout_s=profile.timeout_s,
            extra_headers=profile.extra_headers or None,
        )
    else:
        raise ProfileConfigError(f"unsupported adapter {profile.adapter!r}")
    return PricedModel(inner, profile)


def build_speech_model(profile: ModelProfile) -> SpeechModel:
    """Instantiate the speech adapter for a single profile."""
    _ensure_speech_profile(profile)
    if profile.adapter != "openai_compatible":
        raise ProfileConfigError(f"unsupported speech adapter {profile.adapter!r}")
    inner = OpenAICompatibleSpeechModel(
        base_url=profile.base_url or "",
        model=profile.model or "",
        api_key=_api_key_for_profile(profile),
        timeout_s=profile.timeout_s or 180.0,
        extra_headers=profile.extra_headers or None,
    )
    return PricedSpeechModel(inner, profile)


class PricedModel:
    """Annotates responses with profile name and optional USD cost."""

    def __init__(self, inner: ChatModel, profile: ModelProfile) -> None:
        self._inner = inner
        self._profile = profile
        self.capabilities = inner.capabilities

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        response = self._inner.generate(messages, params=params, tools=tools)
        cost = _compute_cost(response.usage, self._profile)
        return ModelResponse(
            text=response.text,
            tool_calls=response.tool_calls,
            parsed_json=response.parsed_json,
            usage=response.usage,
            latency_ms=response.latency_ms,
            cost_usd=cost,
            model=response.model or self._profile.model,
            profile=self._profile.name,
            finish_reason=response.finish_reason,
        )


def _compute_cost(usage: Usage, profile: ModelProfile) -> float | None:
    if profile.price_in_per_mtok is None or profile.price_out_per_mtok is None:
        return None
    return (usage.input_tokens / 1_000_000.0) * profile.price_in_per_mtok + (
        usage.output_tokens / 1_000_000.0
    ) * profile.price_out_per_mtok


def _compute_speech_cost(duration_s: float | None, profile: ModelProfile) -> float | None:
    if profile.price_per_minute is None:
        if profile.capabilities.on_prem:
            return 0.0
        return None
    if profile.price_per_minute == 0:
        return 0.0
    if duration_s is None:
        return None
    return (duration_s / 60.0) * profile.price_per_minute


class PricedSpeechModel:
    """Annotates transcripts with profile name and optional USD cost."""

    def __init__(self, inner: SpeechModel, profile: ModelProfile) -> None:
        self._inner = inner
        self._profile = profile

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        response = self._inner.transcribe(
            audio, media_type=media_type, language=language, prompt=prompt
        )
        cost = _compute_speech_cost(response.duration_s, self._profile)
        return Transcript(
            text=response.text,
            language=response.language,
            duration_s=response.duration_s,
            latency_ms=response.latency_ms,
            cost_usd=cost,
            model=response.model or self._profile.model,
            profile=self._profile.name,
        )


class FallbackChatModel:
    """Try each model in order; skip to next on LLMClientError (not capability errors)."""

    def __init__(self, models: list[tuple[str, ChatModel]]) -> None:
        if not models:
            raise ValueError("FallbackChatModel requires at least one model")
        self._models = models
        first_caps = models[0][1].capabilities
        on_prem = all(m.capabilities.on_prem for _, m in models)
        self.capabilities = Capabilities(
            tools=first_caps.tools,
            json_schema=first_caps.json_schema,
            streaming=first_caps.streaming,
            context_window=first_caps.context_window,
            on_prem=on_prem,
            vision=first_caps.vision,
        )

    def generate(
        self,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
        tools: Sequence[ToolSpec] | None = None,
    ) -> ModelResponse:
        errors: list[str] = []
        for name, model in self._models:
            try:
                return model.generate(messages, params=params, tools=tools)
            except ModelCapabilityError:
                raise
            except LLMClientError as exc:
                errors.append(f"{name} ({type(exc).__name__})")
        detail = "; ".join(errors)
        raise LLMClientError(f"all models in fallback chain failed: {detail}")


class FallbackSpeechModel:
    """Try each speech model in order; skip to next on LLMClientError."""

    def __init__(self, models: list[tuple[str, SpeechModel]]) -> None:
        if not models:
            raise ValueError("FallbackSpeechModel requires at least one model")
        self._models = models

    def transcribe(
        self,
        audio: bytes,
        *,
        media_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        errors: list[str] = []
        for name, model in self._models:
            try:
                return model.transcribe(
                    audio, media_type=media_type, language=language, prompt=prompt
                )
            except LLMClientError as exc:
                errors.append(f"{name} ({type(exc).__name__})")
        detail = "; ".join(errors)
        raise LLMClientError(f"all speech models in fallback chain failed: {detail}")


def _resolve_chain(name: str, profiles: dict[str, ModelProfile]) -> list[tuple[str, ChatModel]]:
    profile = profiles[name]
    assert_on_prem_chain_allowed(profile, profiles)
    chain_names = [name, *profile.fallback]
    return [(n, build_model(profiles[n])) for n in chain_names]


def _resolve_speech_chain(
    name: str, profiles: dict[str, ModelProfile]
) -> list[tuple[str, SpeechModel]]:
    profile = profiles[name]
    _ensure_speech_profile(profile)
    assert_on_prem_chain_allowed(profile, profiles)
    for fb in profile.fallback:
        fb_profile = profiles.get(fb)
        if fb_profile is not None:
            _ensure_speech_profile(fb_profile)
    chain_names = [name, *profile.fallback]
    return [(n, build_speech_model(profiles[n])) for n in chain_names]


def get_model(
    name: str,
    *,
    profiles: dict[str, ModelProfile] | None = None,
    cache: ResponseCache | None = None,
) -> ChatModel:
    """Resolve a profile (and its fallbacks) to a ChatModel."""
    registry = profiles if profiles is not None else active_profiles()
    if name not in registry:
        known = ", ".join(sorted(registry.keys()))
        raise LLMClientError(f"unknown profile {name!r}; known profiles are {known}")

    models = _resolve_chain(name, registry)
    if len(models) == 1:
        model: ChatModel = models[0][1]
    else:
        model = FallbackChatModel(models)

    if cache is not None:
        model = CachedModel(model, cache, name)
    return TracingModel(model, name)


def get_speech_model(
    name: str,
    *,
    profiles: dict[str, ModelProfile] | None = None,
) -> SpeechModel:
    """Resolve a speech profile (and its fallbacks) to a SpeechModel."""
    registry = profiles if profiles is not None else active_profiles()
    if name not in registry:
        known = ", ".join(sorted(registry.keys()))
        raise LLMClientError(f"unknown profile {name!r}; known profiles are {known}")

    models = _resolve_speech_chain(name, registry)
    if len(models) == 1:
        model: SpeechModel = models[0][1]
    else:
        model = FallbackSpeechModel(models)
    return TracingSpeechModel(model, name)
