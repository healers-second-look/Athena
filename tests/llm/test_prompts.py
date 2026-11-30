"""Prompt registry API and migration snapshots."""

from __future__ import annotations

import pytest

from secondlook.chat.engine import DEFAULT_SYSTEM
from secondlook.chat.plugins import Turn, apply_attachments, apply_post_retrieval_attachments
from secondlook.intake.extraction import ClaudeExtractionBackend
from secondlook.llm.prompts import get_prompt, list_prompts, register
from secondlook.llm.prompts.registry import Prompt as PromptCls
from secondlook.synthesis.generate import SYNTHESIS_SYSTEM_PROMPT, SYSTEM_PROMPT_VERSION

from .prompt_snapshots import PROMPT_SNAPSHOTS


def test_every_registered_prompt_matches_snapshot():
    for prompt in list_prompts():
        assert prompt.text == PROMPT_SNAPSHOTS[prompt.id]


def test_migrated_constants_match_snapshots():
    assert DEFAULT_SYSTEM == PROMPT_SNAPSHOTS["chat.system@1"]
    assert SYNTHESIS_SYSTEM_PROMPT == PROMPT_SNAPSHOTS["synthesis.system@1"]
    assert SYSTEM_PROMPT_VERSION == "synthesis/v1"
    for doc_type, text in ClaudeExtractionBackend._PROMPTS.items():
        assert text == PROMPT_SNAPSHOTS[f"intake.{doc_type}@1"]


def test_plugin_suffixes_match_snapshots():
    base = DEFAULT_SYSTEM
    turn = Turn(message="EGFR", system_prompt=base, sources=[{"n": 1}])
    apply_attachments(
        turn,
        [
            "evidence-grader",
            "mode:explore",
            "mode:strict-evidence",
            "mode:tumor-board",
        ],
    )
    apply_post_retrieval_attachments(turn, ["citation-guard"])
    expected = (
        base
        + PROMPT_SNAPSHOTS["chat.plugin.evidence_grader@1"]
        + PROMPT_SNAPSHOTS["chat.plugin.mode.explore@1"]
        + PROMPT_SNAPSHOTS["chat.plugin.mode.strict_evidence@1"]
        + PROMPT_SNAPSHOTS["chat.plugin.mode.tumor_board@1"]
        + PROMPT_SNAPSHOTS["chat.plugin.citation_guard.with_sources@1"]
    )
    assert turn.system_prompt == expected

    empty = Turn(message="q", system_prompt=base, sources=[])
    apply_post_retrieval_attachments(empty, ["citation-guard"])
    assert (
        empty.system_prompt
        == base + PROMPT_SNAPSHOTS["chat.plugin.citation_guard.without_sources@1"]
    )


def test_get_prompt_latest_and_explicit_version():
    p = get_prompt("chat.system")
    assert p.version == 1
    assert get_prompt("chat.system", version=1).text == p.text


def test_get_prompt_unknown_lists_names():
    with pytest.raises(KeyError, match="known names"):
        get_prompt("does.not.exist")


def test_duplicate_name_version_different_text_raises():
    with pytest.raises(ValueError, match="different text"):
        register(PromptCls(name="chat.system", version=1, text="totally different prompt text"))


def test_prompt_id_and_sha256():
    p = get_prompt("synthesis.system")
    assert p.id == "synthesis.system@1"
    assert len(p.sha256) == 64
