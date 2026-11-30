"""Offline tests for multi-profile eval sweep."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from secondlook.harness.llm_eval import EvalCase
from secondlook.harness.sweep import load_rows, render_matrix, run_sweep
from secondlook.llm.profiles import ModelProfile
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse, Usage


def _fake_profiles(tmp_path: Path) -> dict[str, ModelProfile]:
    good = ModelProfile(
        name="good",
        adapter="mock-outline",
        model="good-model",
        capabilities=Capabilities(),
    )
    bad = ModelProfile(
        name="bad",
        adapter="mock-outline",
        model="bad-model",
        capabilities=Capabilities(),
    )
    return {"good": good, "bad": bad}


def test_run_sweep_writes_expected_rows(monkeypatch, tmp_path):
    cases = [
        EvalCase(input={"question_text": "q1", "signals": []}, expected={"llm_used": True}),
        EvalCase(input={"question_text": "q2", "signals": []}, expected={"llm_used": True}),
    ]

    def fake_synthesis_cases():
        return cases

    def fake_complete(client):
        def _fn(_input):
            return {
                "text": "ok",
                "cited_ids": [],
                "dropped_sentence_count": 0,
                "llm_used": True,
                "retrieved_ids": [],
                "grounded": True,
            }

        return _fn

    monkeypatch.setattr("secondlook.harness.sweep._synthesis_cases", fake_synthesis_cases)
    monkeypatch.setattr(
        "secondlook.harness.sweep.grounded_completion_fn",
        lambda llm_client: fake_complete(llm_client),
    )
    ok = ModelResponse(text="ok", usage=Usage(3, 2), latency_ms=1.0)

    def _model(name, profiles=None, cache=None):
        return FakeChatModel(
            [
                lambda *_a, **_k: ok,
            ]
        )

    monkeypatch.setattr("secondlook.harness.sweep.get_model", _model)
    monkeypatch.setattr("secondlook.harness.sweep._new_run_id", lambda: "test-run-1")

    profiles = _fake_profiles(tmp_path)
    result = run_sweep(
        ["good", "bad"],
        ["synthesis"],
        results_dir=tmp_path,
        profiles_map=profiles,
        run_id="test-run-1",
    )
    assert result.results_path.is_file()
    lines = result.results_path.read_text().strip().splitlines()
    assert len(lines) == 4
    row = json.loads(lines[0])
    for key in (
        "run_id",
        "profile",
        "subsystem",
        "case_id",
        "passed",
        "safety_violation",
        "metrics",
        "latency_ms",
        "input_tokens",
        "output_tokens",
    ):
        assert key in row


def test_erroring_profile_records_error_row_and_continues(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "secondlook.harness.sweep._synthesis_cases",
        lambda: [EvalCase(input={"question_text": "q", "signals": []}, expected={})],
    )

    def boom(name, profiles=None, cache=None):
        if name == "bad":
            raise RuntimeError("no credentials")
        return FakeChatModel([ModelResponse(text="ok")])

    monkeypatch.setattr("secondlook.harness.sweep.get_model", boom)
    monkeypatch.setattr(
        "secondlook.harness.sweep.grounded_completion_fn",
        lambda llm_client: (
            lambda _i: {"text": "", "cited_ids": [], "llm_used": True, "retrieved_ids": []}
        ),
    )

    profiles = _fake_profiles(tmp_path)
    result = run_sweep(
        ["good", "bad"],
        ["synthesis"],
        results_dir=tmp_path,
        profiles_map=profiles,
        run_id="test-run-err",
    )
    rows = [json.loads(line) for line in result.results_path.read_text().splitlines()]
    assert len(rows) == 2
    bad_row = next(r for r in rows if r["profile"] == "bad")
    assert bad_row.get("error")


def test_second_run_does_not_overwrite(monkeypatch, tmp_path):
    monkeypatch.setattr("secondlook.harness.sweep._synthesis_cases", lambda: [])
    monkeypatch.setattr("secondlook.harness.sweep.get_model", lambda *a, **k: FakeChatModel([]))
    profiles = _fake_profiles(tmp_path)
    run_sweep(["good"], ["synthesis"], results_dir=tmp_path, profiles_map=profiles, run_id="run-a")
    with pytest.raises(FileExistsError):
        run_sweep(
            ["good"], ["synthesis"], results_dir=tmp_path, profiles_map=profiles, run_id="run-a"
        )


def test_render_matrix_and_load_rows(tmp_path):
    path_a = tmp_path / "a.jsonl"
    path_b = tmp_path / "b.jsonl"
    rows = [
        {
            "run_id": "r1",
            "profile": "p1",
            "subsystem": "agent",
            "case_id": "c1",
            "passed": True,
            "safety_violation": False,
            "metrics": {
                "citation_faithfulness": 1.0,
                "fabrication_rate": 0.0,
                "gold_recall": 0.5,
                "refusal_correct": True,
            },
            "cost_usd": 0.01,
            "latency_ms": 10.0,
        },
        {
            "run_id": "r1",
            "profile": "p1",
            "subsystem": "synthesis",
            "case_id": "c2",
            "passed": False,
            "safety_violation": True,
            "metrics": {},
            "cost_usd": None,
            "latency_ms": 0.0,
        },
    ]
    path_a.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    path_b.write_text(path_a.read_text())

    loaded = load_rows(tmp_path)
    assert len(loaded) == 4
    md = render_matrix(loaded)
    assert "## agent" in md
    assert "## synthesis" in md
    assert "Pass rate" in md
    assert "Citation faithfulness" in md
