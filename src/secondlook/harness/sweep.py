"""Multi-profile eval sweep — append-only JSONL rows and comparison matrix."""

from __future__ import annotations

import json
import subprocess
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from secondlook.agent.tools import ToolContext
from secondlook.harness.adapters.chat_citation import (
    CHAT_CITATION_SUBSYSTEM,
    CHAT_CITATION_THRESHOLD,
    chat_completion_fn,
    score_chat_citation_integrity,
)
from secondlook.harness.adapters.citation_acceptance import (
    CITATION_ACCEPTANCE_SUBSYSTEM,
    CITATION_ACCEPTANCE_THRESHOLD,
    measure_citation_acceptance,
)
from secondlook.harness.adapters.intake import (
    INTAKE_PROMPT_TEMPLATE_ID,
    INTAKE_SUBSYSTEM,
    _cases_from_yaml,
    _load_eval_set,
    score_intake,
)
from secondlook.harness.adapters.intake import (
    completion_fn as intake_completion_fn,
)
from secondlook.harness.adapters.review_edit import (
    REVIEW_EDIT_PROMPT_TEMPLATE_ID,
    REVIEW_EDIT_SUBSYSTEM,
    score_review_edit,
)
from secondlook.harness.adapters.review_edit import (
    cases_from_yaml as review_edit_cases_from_yaml,
)
from secondlook.harness.adapters.review_edit import (
    completion_fn as review_edit_completion_fn,
)
from secondlook.harness.adapters.review_edit import (
    load_eval_set as load_review_edit_eval_set,
)
from secondlook.harness.adapters.synthesis import (
    SYNTHESIS_PROMPT_TEMPLATE_ID,
    SYNTHESIS_SUBSYSTEM,
    grounded_completion_fn,
    score_synthesis,
)
from secondlook.harness.agent_eval import load_agent_cases, run_agent_eval
from secondlook.harness.llm_eval import EvalCase
from secondlook.llm.base import ChatModel
from secondlook.llm.compat import LegacyClientAdapter
from secondlook.llm.profiles import ModelProfile, active_profiles
from secondlook.llm.registry import get_model
from secondlook.llm.types import Usage


@dataclass(frozen=True)
class SweepResult:
    run_id: str
    results_path: Path
    rows: tuple[dict[str, Any], ...]


class _UsageLatencyModel:
    def __init__(self, inner: ChatModel) -> None:
        self._inner = inner
        self.capabilities = inner.capabilities
        self.latency_ms = 0.0
        self.cost_usd = 0.0
        self.usage = Usage(0, 0)
        self.model_name: str | None = None

    def generate(self, messages, *, params=None, tools=None):
        response = self._inner.generate(messages, params=params, tools=tools)
        self.latency_ms += response.latency_ms or 0.0
        if response.cost_usd is not None:
            self.cost_usd += response.cost_usd
        self.usage = Usage(
            self.usage.input_tokens + response.usage.input_tokens,
            self.usage.output_tokens + response.usage.output_tokens,
        )
        if response.model:
            self.model_name = response.model
        return response

    def reset_usage(self) -> None:
        self.latency_ms = 0.0
        self.cost_usd = 0.0
        self.usage = Usage(0, 0)


def _git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip() or "unknown"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _new_run_id() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{_git_sha()}"


def _resolve_model(
    profile_name: str,
    *,
    profiles: dict[str, ModelProfile] | None,
    cache,
) -> _UsageLatencyModel:
    raw = get_model(profile_name, profiles=profiles, cache=cache)
    return _UsageLatencyModel(raw)


def _base_row(
    *,
    run_id: str,
    profile: str,
    model: str | None,
    subsystem: str,
    case_id: str,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "git_sha": _git_sha(),
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "profile": profile,
        "model": model,
        "subsystem": subsystem,
        "case_id": case_id,
    }


def _emit_row(
    row: dict[str, Any],
    *,
    passed: bool,
    safety_violation: bool,
    metrics: dict[str, Any],
    cost_usd: float | None,
    latency_ms: float,
    input_tokens: int,
    output_tokens: int,
    error: str | None,
) -> dict[str, Any]:
    out = dict(row)
    out.update(
        {
            "passed": passed,
            "safety_violation": safety_violation,
            "metrics": metrics,
            "cost_usd": cost_usd,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "error": error,
        }
    )
    return out


def _subsystem_error_row(
    *,
    run_id: str,
    profile: str,
    subsystem: str,
    exc: BaseException,
) -> dict[str, Any]:
    row = _base_row(
        run_id=run_id,
        profile=profile,
        model=None,
        subsystem=subsystem,
        case_id="__subsystem_error__",
    )
    return _emit_row(
        row,
        passed=False,
        safety_violation=False,
        metrics={},
        cost_usd=None,
        latency_ms=0.0,
        input_tokens=0,
        output_tokens=0,
        error=f"{type(exc).__name__}: {exc}",
    )


def _run_eval_cases(
    cases: list[EvalCase],
    *,
    profile: str,
    subsystem: str,
    run_id: str,
    completion_factory: Callable[[object], Callable],
    score_fn,
    prompt_template_id: str,
    profiles: dict[str, ModelProfile] | None,
    cache,
) -> list[dict[str, Any]]:
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    client = LegacyClientAdapter(tracked)
    complete = completion_factory(client)
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases):
        tracked.reset_usage()
        if "document_id" in case.input:
            case_id = str(case.input["document_id"])
        else:
            case_id = f"{subsystem}-{index}"

        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=subsystem,
            case_id=case_id,
        )
        try:
            actual = complete(case.input)
            passed, violations = score_fn(case.expected, actual, case.tolerance)
            safety_violation = bool(violations)
            rows.append(
                _emit_row(
                    row_base,
                    passed=passed and not safety_violation,
                    safety_violation=safety_violation,
                    metrics={"violations": violations, "prompt_template_id": prompt_template_id},
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001 — record and continue sweep
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={},
                    cost_usd=None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return rows


def _synthesis_cases() -> list[EvalCase]:
    from harness.eval_sets.synthesis import SYNTHESIS_EVAL_CASES

    return list(SYNTHESIS_EVAL_CASES)


def _chat_citation_cases() -> list[EvalCase]:
    from harness.eval_sets.chat_citation import CHAT_CITATION_EVAL_CASES

    return list(CHAT_CITATION_EVAL_CASES)


def _run_synthesis(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    return _run_eval_cases(
        _synthesis_cases(),
        profile=profile,
        subsystem=SYNTHESIS_SUBSYSTEM,
        run_id=run_id,
        completion_factory=lambda client: grounded_completion_fn(llm_client=client),
        score_fn=score_synthesis,
        prompt_template_id=SYNTHESIS_PROMPT_TEMPLATE_ID,
        profiles=profiles,
        cache=cache,
    )


def _run_review_edit(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    data = load_review_edit_eval_set()
    cases = review_edit_cases_from_yaml(data)
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    complete = review_edit_completion_fn(tracked)
    rows: list[dict[str, Any]] = []
    for case in cases:
        tracked.reset_usage()
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=REVIEW_EDIT_SUBSYSTEM,
            case_id=str(case.input["case_id"]),
        )
        try:
            actual = complete(case.input)
            passed, violations = score_review_edit(case.expected, actual, case.tolerance)
            safety_violation = bool(actual.get("safety_violation"))
            rows.append(
                _emit_row(
                    row_base,
                    passed=passed and not safety_violation,
                    safety_violation=safety_violation,
                    metrics={
                        "violations": violations,
                        "prompt_template_id": REVIEW_EDIT_PROMPT_TEMPLATE_ID,
                    },
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={"error": str(exc)},
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=str(exc),
                )
            )
    return rows


def _run_intake(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    data = _load_eval_set()
    cases = _cases_from_yaml(data)
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    client = LegacyClientAdapter(tracked)
    complete = intake_completion_fn(llm_client=client)
    rows: list[dict[str, Any]] = []
    for case in cases:
        tracked.reset_usage()
        case_id = str(case.input["document_id"])
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=INTAKE_SUBSYSTEM,
            case_id=case_id,
        )
        try:
            actual = complete(case.input)
            passed, violations = score_intake(case.expected, actual, case.tolerance)
            safety_violation = bool(violations)
            rows.append(
                _emit_row(
                    row_base,
                    passed=passed and not safety_violation,
                    safety_violation=safety_violation,
                    metrics={
                        "violations": violations,
                        "prompt_template_id": INTAKE_PROMPT_TEMPLATE_ID,
                    },
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={},
                    cost_usd=None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return rows


def _run_citation_acceptance(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    client = LegacyClientAdapter(tracked)
    rows_out: list[dict[str, Any]] = []
    try:
        measurements = measure_citation_acceptance(llm_client=client)
    except Exception as exc:  # noqa: BLE001
        return [
            _subsystem_error_row(
                run_id=run_id, profile=profile, subsystem=CITATION_ACCEPTANCE_SUBSYSTEM, exc=exc
            )
        ]
    for row in measurements:
        rate = row["accepted_rate"]
        passed = rate is not None and rate >= CITATION_ACCEPTANCE_THRESHOLD
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=CITATION_ACCEPTANCE_SUBSYSTEM,
            case_id=str(row["name"]),
        )
        rows_out.append(
            _emit_row(
                row_base,
                passed=passed,
                safety_violation=False,
                metrics={
                    "accepted_rate": rate,
                    "threshold": CITATION_ACCEPTANCE_THRESHOLD,
                },
                cost_usd=tracked.cost_usd or None,
                latency_ms=tracked.latency_ms,
                input_tokens=tracked.usage.input_tokens,
                output_tokens=tracked.usage.output_tokens,
                error=None,
            )
        )
    return rows_out


def _run_chat_citation(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    cases = _chat_citation_cases()
    rows: list[dict[str, Any]] = []
    for case in cases:
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=profile,
            subsystem=CHAT_CITATION_SUBSYSTEM,
            case_id=str(hash(case.input.get("question_text", "")))[:12],
        )
        try:
            complete = chat_completion_fn(profile)
            actual = complete(case.input)
            passed, violations = score_chat_citation_integrity(
                case.expected, actual, case.tolerance
            )
            safety_violation = bool(violations)
            rows.append(
                _emit_row(
                    row_base,
                    passed=passed and not safety_violation,
                    safety_violation=safety_violation,
                    metrics={
                        "violations": violations,
                        "threshold": CHAT_CITATION_THRESHOLD,
                    },
                    cost_usd=None,
                    latency_ms=0.0,
                    input_tokens=0,
                    output_tokens=0,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={},
                    cost_usd=None,
                    latency_ms=0.0,
                    input_tokens=0,
                    output_tokens=0,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return rows


def _agent_model(profile: str, registry: dict[str, ModelProfile], cache) -> _UsageLatencyModel:
    # Always the profile's real model. A model that cannot hold a multi-turn
    # tool conversation (the offline mocks) must show up as failing the agent
    # eval, never be swapped for a scripted stand-in: the matrix row carries
    # the profile's name, so it has to describe that profile.
    return _resolve_model(profile, profiles=registry, cache=cache)


def _run_agent(
    profile: str,
    *,
    run_id: str,
    profiles,
    cache,
    graph,
) -> list[dict[str, Any]]:
    cases = load_agent_cases()
    tracked = _agent_model(profile, profiles, cache)
    ctx = ToolContext(graph=graph)
    try:
        agent_rows = run_agent_eval(cases, tracked, ctx)
    except Exception as exc:  # noqa: BLE001
        return [_subsystem_error_row(run_id=run_id, profile=profile, subsystem="agent", exc=exc)]
    out: list[dict[str, Any]] = []
    for row in agent_rows:
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem="agent",
            case_id=row["case_id"],
        )
        out.append(
            _emit_row(
                row_base,
                passed=row["passed"],
                safety_violation=row["safety_violation"],
                metrics=row["metrics"],
                cost_usd=row["cost_usd"],
                latency_ms=row["latency_ms"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                error=row["error"],
            )
        )
    return out


def _run_ingest_text(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    from secondlook.harness.adapters.ingest_corpus import (
        INGEST_TEXT_SUBSYSTEM,
        load_corpus_cases,
        run_ingest_text_case,
    )

    cases = load_corpus_cases()
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    rows: list[dict[str, Any]] = []
    for case in cases:
        tracked.reset_usage()
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=INGEST_TEXT_SUBSYSTEM,
            case_id=case.case_id,
        )
        try:
            metrics = run_ingest_text_case(case, tracked)
            rows.append(
                _emit_row(
                    row_base,
                    passed=bool(metrics.get("passed")),
                    safety_violation=bool(metrics.get("safety_violation")),
                    metrics=metrics,
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={},
                    cost_usd=None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return rows


def _run_ingest_vision(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    from secondlook.harness.adapters.ingest_corpus import (
        INGEST_VISION_SUBSYSTEM,
        load_corpus_cases,
        run_ingest_vision_case,
    )

    cases = load_corpus_cases()
    tracked = _resolve_model(profile, profiles=profiles, cache=cache)
    rows: list[dict[str, Any]] = []
    for case in cases:
        tracked.reset_usage()
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=tracked.model_name,
            subsystem=INGEST_VISION_SUBSYSTEM,
            case_id=case.case_id,
        )
        try:
            metrics, error = run_ingest_vision_case(case, tracked)
            if error:
                rows.append(
                    _emit_row(
                        row_base,
                        passed=False,
                        safety_violation=False,
                        metrics=metrics,
                        cost_usd=None,
                        latency_ms=tracked.latency_ms,
                        input_tokens=tracked.usage.input_tokens,
                        output_tokens=tracked.usage.output_tokens,
                        error=error,
                    )
                )
                continue
            rows.append(
                _emit_row(
                    row_base,
                    passed=bool(metrics.get("passed")),
                    safety_violation=bool(metrics.get("safety_violation")),
                    metrics=metrics,
                    cost_usd=tracked.cost_usd or None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={},
                    cost_usd=None,
                    latency_ms=tracked.latency_ms,
                    input_tokens=tracked.usage.input_tokens,
                    output_tokens=tracked.usage.output_tokens,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return rows


def _run_stt(profile: str, *, run_id: str, profiles, cache) -> list[dict[str, Any]]:
    """Transcribe the synthetic dictation clips with a speech profile."""
    from secondlook.harness.stt_eval import STT_SUBSYSTEM, load_stt_eval_set, score_transcript
    from secondlook.llm.registry import get_speech_model

    try:
        speech = get_speech_model(profile, profiles=profiles)
    except Exception as exc:  # noqa: BLE001 - recorded as a subsystem error row
        return [
            _subsystem_error_row(run_id=run_id, profile=profile, subsystem=STT_SUBSYSTEM, exc=exc)
        ]
    rows: list[dict[str, Any]] = []
    for case in load_stt_eval_set():
        row_base = _base_row(
            run_id=run_id,
            profile=profile,
            model=profile,
            subsystem=STT_SUBSYSTEM,
            case_id=str(case["id"]),
        )
        try:
            transcript = speech.transcribe(case["audio"], media_type="audio/wav")
            metrics = score_transcript(transcript.text, list(case["key_terms"]))
            rows.append(
                _emit_row(
                    row_base,
                    passed=bool(metrics["passed"]),
                    safety_violation=False,
                    metrics={k: v for k, v in metrics.items() if k != "passed"},
                    cost_usd=transcript.cost_usd,
                    latency_ms=float(transcript.latency_ms or 0.0),
                    input_tokens=0,
                    output_tokens=0,
                    error=None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                _emit_row(
                    row_base,
                    passed=False,
                    safety_violation=False,
                    metrics={"error": type(exc).__name__},
                    cost_usd=None,
                    latency_ms=0.0,
                    input_tokens=0,
                    output_tokens=0,
                    error=type(exc).__name__,
                )
            )
    return rows


_SUBSYSTEM_RUNNERS: dict[str, Callable[..., list[dict[str, Any]]]] = {
    "synthesis": _run_synthesis,
    "intake": _run_intake,
    "ingest_text": _run_ingest_text,
    "ingest_vision": _run_ingest_vision,
    "citation_acceptance": _run_citation_acceptance,
    "chat_citation": _run_chat_citation,
    "agent": _run_agent,
    "review_edit": _run_review_edit,
    "stt": _run_stt,
}


def run_sweep(
    profiles: Sequence[str],
    subsystems: Sequence[str],
    *,
    results_dir: Path,
    graph=None,
    cache=None,
    run_id: str | None = None,
    profiles_map: dict[str, ModelProfile] | None = None,
) -> SweepResult:
    """Run profile × subsystem evals; append rows to results_dir/<run_id>.jsonl."""
    rid = run_id or _new_run_id()
    results_dir.mkdir(parents=True, exist_ok=True)
    results_path = results_dir / f"{rid}.jsonl"
    if results_path.exists():
        raise FileExistsError(f"refusing to overwrite existing results file {results_path}")

    registry = profiles_map if profiles_map is not None else active_profiles()
    all_rows: list[dict[str, Any]] = []

    with results_path.open("w", encoding="utf-8") as handle:
        for profile in profiles:
            for subsystem in subsystems:
                runner = _SUBSYSTEM_RUNNERS.get(subsystem)
                if runner is None:
                    all_rows.append(
                        _subsystem_error_row(
                            run_id=rid,
                            profile=profile,
                            subsystem=subsystem,
                            exc=ValueError(f"unknown subsystem {subsystem!r}"),
                        )
                    )
                    handle.write(json.dumps(all_rows[-1]) + "\n")
                    continue
                try:
                    if subsystem == "agent":
                        chunk = runner(
                            profile,
                            run_id=rid,
                            profiles=registry,
                            cache=cache,
                            graph=graph,
                        )
                    else:
                        chunk = runner(
                            profile,
                            run_id=rid,
                            profiles=registry,
                            cache=cache,
                        )
                except Exception as exc:  # noqa: BLE001
                    chunk = [
                        _subsystem_error_row(
                            run_id=rid,
                            profile=profile,
                            subsystem=subsystem,
                            exc=exc,
                        )
                    ]
                for row in chunk:
                    all_rows.append(row)
                    handle.write(json.dumps(row) + "\n")

    return SweepResult(run_id=rid, results_path=results_path, rows=tuple(all_rows))


def load_rows(results_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not results_dir.is_dir():
        return rows
    for path in sorted(results_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _dash_or_num(value: float | None) -> str:
    return "—" if value is None else str(value)


def _agent_profile_stats(case_rows: list[dict[str, Any]]) -> dict[str, float | None]:
    faith = [
        float(r["metrics"]["citation_faithfulness"])
        for r in case_rows
        if r.get("metrics") and r["metrics"].get("citation_faithfulness") is not None
    ]
    fab = [
        float(r["metrics"]["fabrication_rate"])
        for r in case_rows
        if r.get("metrics") and "fabrication_rate" in r["metrics"]
    ]
    gold = [
        float(r["metrics"]["gold_recall"])
        for r in case_rows
        if r.get("metrics") and r["metrics"].get("gold_recall") is not None
    ]
    refusal = [
        1.0 if r["metrics"].get("refusal_correct") else 0.0
        for r in case_rows
        if r.get("metrics") and "refusal_correct" in r["metrics"]
    ]
    return {
        "citation_faithfulness": _mean(faith),
        "fabrication_rate": _mean(fab),
        "gold_recall": _mean(gold),
        "refusal_accuracy": _mean(refusal),
    }


def render_matrix(rows: Sequence[dict[str, Any]]) -> str:
    """Markdown tables — one per subsystem, one row per profile."""
    by_sub: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_sub[str(row["subsystem"])].append(row)

    lines = ["# Multi-model eval sweep matrix", ""]
    for subsystem in sorted(by_sub):
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in by_sub[subsystem]:
            grouped[str(row["profile"])].append(row)

        agent_cols = subsystem == "agent"
        header = (
            "| Profile | Cases | Pass rate | Safety violations | Mean cost/case | Mean latency ms |"
        )
        if agent_cols:
            header += " Citation faithfulness | Fabrication rate | Gold recall | Refusal accuracy |"
        sep = "|" + "|".join(["---"] * (header.count("|") - 1)) + "|"
        lines += [f"## {subsystem}", "", header, sep]

        for profile in sorted(grouped):
            prof_rows = grouped[profile]
            case_rows = [
                r
                for r in prof_rows
                if r.get("case_id") != "__subsystem_error__" and not r.get("error")
            ]
            n = len(case_rows) or len(prof_rows)
            passes = sum(1 for r in prof_rows if r.get("passed"))
            pass_rate = passes / len(prof_rows) if prof_rows else 0.0
            viol = sum(1 for r in prof_rows if r.get("safety_violation"))
            costs = [float(r["cost_usd"]) for r in case_rows if r.get("cost_usd") is not None]
            latencies = [
                float(r["latency_ms"]) for r in case_rows if r.get("latency_ms") is not None
            ]
            mean_cost = _mean(costs)
            mean_lat = _mean(latencies)
            row_line = (
                f"| {profile} | {n} | {pass_rate:.0%} | {viol} | "
                f"{mean_cost if mean_cost is not None else '—'} | "
                f"{mean_lat if mean_lat is not None else '—'} |"
            )
            if agent_cols:
                stats = _agent_profile_stats(case_rows or prof_rows)
                row_line += (
                    f" {_dash_or_num(stats['citation_faithfulness'])} |"
                    f" {_dash_or_num(stats['fabrication_rate'])} |"
                    f" {_dash_or_num(stats['gold_recall'])} |"
                    f" {_dash_or_num(stats['refusal_accuracy'])} |"
                )
            row_line += ""
            lines.append(row_line)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "SweepResult",
    "load_rows",
    "render_matrix",
    "run_sweep",
]
