"""Versioned prompt registry."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

_REGISTRY: dict[tuple[str, int], Prompt] = {}


@dataclass(frozen=True)
class Prompt:
    """Immutable registered prompt text with version metadata."""

    name: str
    version: int
    text: str

    @property
    def id(self) -> str:
        return f"{self.name}@{self.version}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


def register(prompt: Prompt) -> None:
    """Register a prompt; duplicate name+version with different text raises."""
    key = (prompt.name, prompt.version)
    existing = _REGISTRY.get(key)
    if existing is not None and existing.text != prompt.text:
        raise ValueError(
            f"prompt {prompt.id!r} already registered with different text "
            f"(existing sha256={existing.sha256}, new sha256={prompt.sha256})"
        )
    _REGISTRY[key] = prompt


def _known_names() -> list[str]:
    return sorted({name for name, _ in _REGISTRY})


def get_prompt(name: str, version: int | None = None) -> Prompt:
    """Return a registered prompt; latest version when version is None."""
    if version is None:
        versions = [v for n, v in _REGISTRY if n == name]
        if not versions:
            known = ", ".join(_known_names())
            raise KeyError(f"unknown prompt {name!r}; known names are {known}")
        version = max(versions)
    key = (name, version)
    try:
        return _REGISTRY[key]
    except KeyError:
        known = ", ".join(_known_names())
        raise KeyError(f"unknown prompt {name!r}@{version}; known names are {known}") from None


def list_prompts() -> list[Prompt]:
    """All registered prompts sorted by name and version."""
    return sorted(_REGISTRY.values(), key=lambda p: (p.name, p.version))
