"""Task-oriented model routes from eval sweep results (offline generation only)."""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from secondlook.llm.profiles import ModelProfile, ProfileConfigError, active_profiles
from secondlook.llm.registry import (
    FallbackChatModel,
    FallbackSpeechModel,
    build_model,
    build_speech_model,
)
from secondlook.llm.speech import SpeechModel
from secondlook.llm.trace import TracingModel, TracingSpeechModel
from secondlook.synthesis.llm_client import LLMClientError

TASKS = (
    "chat",
    "agent",
    "synthesis",
    "intake_extraction",
    "criteria_extraction",
    "intake_vision",
    "stt",
    "review_edit",
)

SUBSYSTEM_TO_TASK: dict[str, str] = {
    "chat.engine": "chat",
    "agent": "agent",
    "synthesis": "synthesis",
    "citation_acceptance": "synthesis",
    "intake": "intake_extraction",
    "ingest_text": "intake_extraction",
    "ingest_vision": "intake_vision",
    "review_edit": "review_edit",
    "stt": "stt",
}

TASK_SUBSYSTEMS: dict[str, tuple[str, ...]] = {
    "stt": ("stt",),
    "chat": ("chat.engine",),
    "agent": ("agent",),
    "synthesis": ("synthesis", "citation_acceptance"),
    "intake_extraction": ("intake", "ingest_text"),
    "intake_vision": ("ingest_vision",),
    "review_edit": ("review_edit",),
}


@dataclass(frozen=True)
class TaskPolicy:
    on_prem_required: bool = False
    max_fabrication_rate: float = 0.0
    min_pass_rate: float = 0.5
    # Fraction of evaluated cases allowed to contain a safety violation. 0.0 (the
    # default) means any single violation excludes the model. A policy may raise
    # it ONLY for tasks whose every output is shown to a clinician for review with
    # its verification status (intake extraction, vision extraction, review
    # edits) — never for tasks whose output reaches the record unreviewed.
    max_safety_violation_rate: float = 0.0


@dataclass(frozen=True)
class RoutingPolicy:
    max_fallbacks: int = 2
    score_weights: dict[str, float] = field(
        default_factory=lambda: {
            "pass_rate": 1.0,
            "mean_cost": 0.0,
            "mean_latency": 0.0,
        }
    )
    tasks: dict[str, TaskPolicy] = field(default_factory=dict)

    def task_policy(self, task: str) -> TaskPolicy:
        if task in self.tasks:
            return self.tasks[task]
        on_prem = task in {
            "intake_extraction",
            "agent",
            "intake_vision",
            "stt",
            "review_edit",
        }
        return TaskPolicy(on_prem_required=on_prem)


def default_routing_policy() -> RoutingPolicy:
    return RoutingPolicy(
        tasks={
            "intake_extraction": TaskPolicy(on_prem_required=True),
            "agent": TaskPolicy(on_prem_required=True),
            "intake_vision": TaskPolicy(on_prem_required=True),
            "stt": TaskPolicy(on_prem_required=True),
            "review_edit": TaskPolicy(on_prem_required=True),
        }
    )


def _policy_from_mapping(data: Mapping[str, Any] | None) -> RoutingPolicy:
    if not data:
        return default_routing_policy()
    tasks_raw = data.get("tasks") or {}
    tasks: dict[str, TaskPolicy] = {}
    if isinstance(tasks_raw, dict):
        for name, raw in tasks_raw.items():
            if not isinstance(raw, dict):
                continue
            tasks[str(name)] = TaskPolicy(
                on_prem_required=bool(raw.get("on_prem_required", False)),
                max_fabrication_rate=float(raw.get("max_fabrication_rate", 0.0)),
                min_pass_rate=float(raw.get("min_pass_rate", 0.5)),
                max_safety_violation_rate=float(raw.get("max_safety_violation_rate", 0.0)),
            )
    score_weights = data.get("score_weights")
    weights = default_routing_policy().score_weights
    if isinstance(score_weights, dict):
        weights = {str(k): float(v) for k, v in score_weights.items()}
    max_fallbacks = int(data.get("max_fallbacks", 2))
    return RoutingPolicy(max_fallbacks=max_fallbacks, score_weights=weights, tasks=tasks)


def load_routing_policy(path: str | Path | None) -> RoutingPolicy:
    if path is None:
        return default_routing_policy()
    file_path = Path(path)
    data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{file_path}: policy root must be a mapping")
    return _policy_from_mapping(data)


def _mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _latest_rows_by_profile_subsystem(
    rows: Sequence[dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in rows:
        key = (str(row["profile"]), str(row["subsystem"]))
        grouped[key][str(row["run_id"])].append(row)

    latest: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for key, by_run in grouped.items():
        best_run = max(
            by_run.keys(),
            key=lambda run_id, runs=by_run: max(str(r["timestamp"]) for r in runs[run_id]),
        )
        latest[key] = by_run[best_run]
    return latest


def _agent_fabrication_rate(case_rows: Sequence[dict[str, Any]]) -> float:
    rates = [
        float(r["metrics"]["fabrication_rate"])
        for r in case_rows
        if r.get("metrics") and "fabrication_rate" in r["metrics"]
    ]
    return _mean(rates) or 0.0


def _profile_candidate_stats(task_rows: list[dict[str, Any]]) -> dict[str, Any]:
    case_rows = [
        r for r in task_rows if r.get("case_id") != "__subsystem_error__" and not r.get("error")
    ]
    n_cases = len(case_rows) or len(task_rows)
    passes = sum(1 for r in task_rows if r.get("passed"))
    pass_rate = passes / len(task_rows) if task_rows else 0.0
    safety_violations = sum(1 for r in task_rows if r.get("safety_violation"))
    costs = [float(r["cost_usd"]) for r in case_rows if r.get("cost_usd") is not None]
    latencies = [float(r["latency_ms"]) for r in case_rows if r.get("latency_ms") is not None]
    fabrication_rate = _agent_fabrication_rate(case_rows or task_rows)
    return {
        "pass_rate": pass_rate,
        "safety_violations": safety_violations,
        "fabrication_rate": fabrication_rate,
        "mean_cost": _mean(costs),
        "mean_latency": _mean(latencies),
        "case_count": n_cases,
        "has_subsystem_error": any(r.get("case_id") == "__subsystem_error__" for r in task_rows),
    }


def _exclusion_reason(
    profile: str,
    stats: dict[str, Any],
    *,
    policy: TaskPolicy,
    profiles: dict[str, ModelProfile],
) -> str | None:
    if profile not in profiles:
        return "profile_not_in_active_profiles"
    if stats["has_subsystem_error"]:
        return "subsystem_error"
    cases = max(1, int(stats.get("case_count") or 0))
    if stats["safety_violations"] / cases > policy.max_safety_violation_rate:
        return "safety_violation"
    if stats["fabrication_rate"] > policy.max_fabrication_rate:
        return "fabrication_rate_above_max"
    if stats["pass_rate"] < policy.min_pass_rate:
        return "pass_rate_below_min"
    prof = profiles[profile]
    if policy.on_prem_required and not prof.capabilities.on_prem:
        return "off_prem_not_allowed"
    return None


def _rank_key(
    profile: str,
    stats: dict[str, Any],
    *,
    profiles: dict[str, ModelProfile],
) -> tuple[float, float, float, str]:
    mean_cost = stats["mean_cost"]
    if mean_cost is None:
        mean_cost = 0.0
    mean_lat = stats["mean_latency"]
    if mean_lat is None:
        mean_lat = 0.0
    return (-stats["pass_rate"], mean_cost, mean_lat, profile)


@dataclass(frozen=True)
class TaskRoute:
    primary: str | None
    fallbacks: tuple[str, ...]
    candidates: tuple[dict[str, Any], ...]
    excluded: dict[str, str]
    no_primary_reason: str | None = None


@dataclass(frozen=True)
class RoutesDoc:
    generated_at: str
    source_run_ids: tuple[str, ...]
    policy: RoutingPolicy
    tasks: dict[str, TaskRoute]

    def to_yaml_dict(self) -> dict[str, Any]:
        policy_dict: dict[str, Any] = {
            "max_fallbacks": self.policy.max_fallbacks,
            "score_weights": dict(self.policy.score_weights),
            "tasks": {
                name: {
                    "on_prem_required": self.policy.task_policy(name).on_prem_required,
                    "max_fabrication_rate": self.policy.task_policy(name).max_fabrication_rate,
                    "min_pass_rate": self.policy.task_policy(name).min_pass_rate,
                    "max_safety_violation_rate": (
                        self.policy.task_policy(name).max_safety_violation_rate
                    ),
                }
                for name in TASKS
                if name != "criteria_extraction"
            },
        }
        tasks_out: dict[str, Any] = {}
        for task, route in self.tasks.items():
            task_entry: dict[str, Any] = {
                "primary": route.primary,
                "fallbacks": list(route.fallbacks),
                "candidates": list(route.candidates),
                "excluded": dict(route.excluded),
            }
            if route.no_primary_reason:
                task_entry["no_primary_reason"] = route.no_primary_reason
            tasks_out[task] = task_entry
        return {
            "generated_at": self.generated_at,
            "source_run_ids": list(self.source_run_ids),
            "policy": policy_dict,
            "tasks": tasks_out,
        }

    def to_yaml(self) -> str:
        header = "# GENERATED — review before use\n"
        body = yaml.safe_dump(
            self.to_yaml_dict(),
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )
        return header + body


def build_routes(
    rows: Sequence[dict[str, Any]],
    profiles: dict[str, ModelProfile],
    policy: RoutingPolicy | None = None,
) -> RoutesDoc:
    """Select per-task primary and fallback profiles from sweep rows."""
    pol = policy or default_routing_policy()
    latest = _latest_rows_by_profile_subsystem(rows)
    run_ids = sorted({str(r["run_id"]) for r in rows})

    tasks_out: dict[str, TaskRoute] = {}
    for task in TASKS:
        if task == "criteria_extraction":
            tasks_out[task] = TaskRoute(
                primary=None,
                fallbacks=(),
                candidates=(),
                excluded={},
                no_primary_reason="no_automatic_route_from_sweep",
            )
            continue

        task_policy = pol.task_policy(task)
        subsystems = TASK_SUBSYSTEMS.get(task, ())
        by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for subsystem in subsystems:
            for (profile, sub), sub_rows in latest.items():
                if sub == subsystem:
                    by_profile[profile].extend(sub_rows)

        candidates_stats: dict[str, dict[str, Any]] = {}
        excluded: dict[str, str] = {}
        for profile, task_rows in sorted(by_profile.items()):
            stats = _profile_candidate_stats(task_rows)
            candidates_stats[profile] = stats
            reason = _exclusion_reason(profile, stats, policy=task_policy, profiles=profiles)
            if reason:
                excluded[profile] = reason

        survivors = [profile for profile in candidates_stats if profile not in excluded]
        survivors.sort(key=lambda p: _rank_key(p, candidates_stats[p], profiles=profiles))

        fallbacks: list[str] = []
        if survivors:
            primary = survivors[0]
            for candidate in survivors[1:]:
                if len(fallbacks) >= pol.max_fallbacks:
                    break
                if task_policy.on_prem_required:
                    prof = profiles[candidate]
                    if not prof.capabilities.on_prem:
                        continue
                fallbacks.append(candidate)
        else:
            primary = None

        candidate_rows = [
            {
                "profile": name,
                "pass_rate": stats["pass_rate"],
                "safety_violations": stats["safety_violations"],
                "fabrication_rate": stats["fabrication_rate"],
                "mean_cost": stats["mean_cost"],
                "mean_latency": stats["mean_latency"],
            }
            for name, stats in sorted(candidates_stats.items())
        ]
        no_reason = None if primary else "no_eligible_profile"
        tasks_out[task] = TaskRoute(
            primary=primary,
            fallbacks=tuple(fallbacks),
            candidates=tuple(candidate_rows),
            excluded=excluded,
            no_primary_reason=no_reason,
        )

    return RoutesDoc(
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        source_run_ids=tuple(run_ids),
        policy=pol,
        tasks=tasks_out,
    )


def _routes_path(path: str | Path | None) -> Path:
    raw = path if path is not None else os.environ.get("ATHENA_MODEL_ROUTES")
    if not raw or not str(raw).strip():
        raise LLMClientError("ATHENA_MODEL_ROUTES is not set")
    return Path(str(raw).strip())


def load_routes(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    if text.startswith("# GENERATED"):
        lines = text.splitlines()
        text = "\n".join(line for line in lines if not line.startswith("# GENERATED"))
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError(f"{file_path}: routes file root must be a mapping")
    return data


def get_model_for_task(
    task: str,
    *,
    routes_path: str | Path | None = None,
    profiles: dict[str, ModelProfile] | None = None,
):
    """Resolve the committed route file to a ChatModel (primary + fallbacks)."""
    if task not in TASKS:
        raise LLMClientError(f"unknown task {task!r}")
    path = _routes_path(routes_path)
    if not path.is_file():
        raise LLMClientError(f"routes file not found: {path}")

    data = load_routes(path)
    tasks_raw = data.get("tasks") or {}
    task_entry = tasks_raw.get(task) if isinstance(tasks_raw, dict) else None
    if not isinstance(task_entry, dict):
        raise LLMClientError(f"no route for task {task!r}")

    primary = task_entry.get("primary")
    if not primary:
        raise LLMClientError(f"no route for task {task!r}")

    policy_data = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    policy = _policy_from_mapping(policy_data)
    task_policy = policy.task_policy(task)

    fallbacks_raw = task_entry.get("fallbacks") or []
    chain_names = [str(primary)]
    for name in fallbacks_raw:
        chain_names.append(str(name))

    registry = profiles if profiles is not None else active_profiles()
    for name in chain_names:
        if name not in registry:
            raise LLMClientError(f"unknown profile {name!r} in route for task {task!r}")
        prof = registry[name]
        if task_policy.on_prem_required and not prof.capabilities.on_prem:
            raise ProfileConfigError(
                f"task {task!r} requires on-prem; profile {name!r} is not on_prem"
            )

    # Each route member is that single profile: its own `fallback:` list is NOT
    # followed here. The route already spells out the fallbacks it allows, and
    # following a profile's chain could reach an off-prem model (via
    # allow_offprem_fallback) inside a task that requires on-prem.
    models = [(n, build_model(registry[n])) for n in chain_names]
    model = models[0][1] if len(models) == 1 else FallbackChatModel(models)
    return TracingModel(model, f"route:{task}")


def get_speech_model_for_task(
    task: str = "stt",
    *,
    routes_path: str | Path | None = None,
    profiles: dict[str, ModelProfile] | None = None,
) -> SpeechModel:
    """Resolve the committed route file to a SpeechModel (primary + fallbacks)."""
    if task not in TASKS:
        raise LLMClientError(f"unknown task {task!r}")
    path = _routes_path(routes_path)
    if not path.is_file():
        raise LLMClientError(f"routes file not found: {path}")

    data = load_routes(path)
    tasks_raw = data.get("tasks") or {}
    task_entry = tasks_raw.get(task) if isinstance(tasks_raw, dict) else None
    if not isinstance(task_entry, dict):
        raise LLMClientError(f"no route for task {task!r}")

    primary = task_entry.get("primary")
    if not primary:
        raise LLMClientError(f"no route for task {task!r}")

    policy_data = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    policy = _policy_from_mapping(policy_data)
    task_policy = policy.task_policy(task)

    fallbacks_raw = task_entry.get("fallbacks") or []
    chain_names = [str(primary)]
    for name in fallbacks_raw:
        chain_names.append(str(name))

    registry = profiles if profiles is not None else active_profiles()
    for name in chain_names:
        if name not in registry:
            raise LLMClientError(f"unknown profile {name!r} in route for task {task!r}")
        prof = registry[name]
        if prof.kind != "speech":
            raise ProfileConfigError(f"task {task!r} speech route requires speech profile {name!r}")
        if task_policy.on_prem_required and not prof.capabilities.on_prem:
            raise ProfileConfigError(
                f"task {task!r} requires on-prem; profile {name!r} is not on_prem"
            )

    models = [(n, build_speech_model(registry[n])) for n in chain_names]
    model: SpeechModel = models[0][1] if len(models) == 1 else FallbackSpeechModel(models)
    return TracingSpeechModel(model, f"route:{task}")


def build_routes_from_results_dir(
    results_dir: Path,
    profiles: dict[str, ModelProfile],
    policy: RoutingPolicy | None = None,
) -> RoutesDoc:
    from secondlook.harness.sweep import load_rows  # eval-only dependency

    rows = load_rows(results_dir)
    return build_routes(rows, profiles, policy)


__all__ = [
    "ROUTING_ENV_VAR",
    "RoutesDoc",
    "RoutingPolicy",
    "TaskPolicy",
    "TASKS",
    "SUBSYSTEM_TO_TASK",
    "build_routes",
    "build_routes_from_results_dir",
    "default_routing_policy",
    "get_model_for_task",
    "get_speech_model_for_task",
    "load_routes",
    "load_routing_policy",
]

ROUTING_ENV_VAR = "ATHENA_MODEL_ROUTES"
