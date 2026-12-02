"""Prompt registry and built-in clinical prompts."""

from __future__ import annotations

from secondlook.llm.prompts import _builtin as _builtin  # noqa: F401
from secondlook.llm.prompts.registry import Prompt, get_prompt, list_prompts, register

__all__ = ["Prompt", "get_prompt", "list_prompts", "register"]
