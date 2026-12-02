"""Offline tests for sweep-derived task routing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from secondlook.llm.compat import LegacyClientAdapter
from secondlook.llm.profiles import ModelProfile, ProfileConfigError
from secondlook.llm.routing import (
    RoutingPolicy,
    TaskPolicy,
    build_routes,
    get_model_for_task,
    load_routes,
)
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse
from secondlook.synthesis.llm_client import LLMClientError


def _row(
    *,
    profile: str,
    subsystem: str,
    run_id: str = "run-1",
    timestamp: str = "2026-01-01T00:00:00+00:00",
    case_id: str = "c1",
    passed: bool = True,
    safety_violation: bool = False,
    metrics: dict | None = None,
    cost_usd: float | None = 0.01,
    latency_ms: float = 10.0,
    error: str | None = None,
) -> dict:
    return {
        "run_id": run_id,
        "git_sha": "abc",
        "timestamp": timestamp,
        "profile": profile,
        "model": profile,
        "subsystem": subsystem,
        "case_id": case_id,
        "passed": passed,
        "safety_violation": safety_violation,
        "metrics": metrics or {},
        "cost_usd": cost_usd,
        "latency_ms": latency_ms,
        "input_tokens": 1,
        "output_tokens": 1,
        "error": error,
    }


def _profiles() -> dict[str, ModelProfile]:
    return {
        "on-prem-a": ModelProfile(
            name="on-prem-a",
            adapter="mock-outline",
            model="on-prem-a",
            capabilities=Capabilities(on_prem=True),
            price_in_per_mtok=1.0,
            price_out_per_mtok=1.0,
        ),
        "on-prem-b": ModelProfile(
            name="on-prem-b",
            adapter="mock-terse",
            model="on-prem-b",
            capabilities=Capabilities(on_prem=True),
        ),
        "cloud-c": ModelProfile(
            name="cloud-c",
            adapter="mock-outline",
            model="cloud-c",
            capabilities=Capabilities(on_prem=False),
        ),
    }


def test_safety_violation_excludes_despite_best_pass_rate():
    rows = [
        _row(profile="on-prem-a", subsystem="chat.engine", passed=True),
        _row(profile="cloud-c", subsystem="chat.engine", passed=True, safety_violation=True),
    ]
    doc = build_routes(rows, _profiles())
    route = doc.tasks["chat"]
    assert route.primary == "on-prem-a"
    assert route.excluded["cloud-c"] == "safety_violation"


def test_subsystem_error_row_excludes_profile():
    rows = [
        _row(
            profile="on-prem-a",
            subsystem="agent",
            case_id="__subsystem_error__",
            passed=False,
            error="boom",
        ),
    ]
    agent_policy = RoutingPolicy(tasks={"agent": TaskPolicy(on_prem_required=True)})
    doc = build_routes(rows, _profiles(), agent_policy)
    assert doc.tasks["agent"].primary is None
    assert doc.tasks["agent"].excluded["on-prem-a"] == "subsystem_error"


def test_fabrication_rate_gate_excludes_agent_profile():
    rows = [
        _row(
            profile="on-prem-a",
            subsystem="agent",
            passed=True,
            metrics={"fabrication_rate": 0.0},
        ),
        _row(
            profile="on-prem-b",
            subsystem="agent",
            passed=True,
            metrics={"fabrication_rate": 0.5},
        ),
    ]
    policy = RoutingPolicy(
        tasks={"agent": TaskPolicy(on_prem_required=True, max_fabrication_rate=0.0)}
    )
    doc = build_routes(rows, _profiles(), policy)
    assert doc.tasks["agent"].primary == "on-prem-a"
    assert doc.tasks["agent"].excluded["on-prem-b"] == "fabrication_rate_above_max"


def test_on_prem_required_never_routes_off_prem():
    rows = [
        _row(profile="cloud-c", subsystem="chat.engine", passed=True),
        _row(profile="on-prem-a", subsystem="chat.engine", passed=False),
    ]
    policy = RoutingPolicy(tasks={"chat": TaskPolicy(on_prem_required=True, min_pass_rate=0.0)})
    doc = build_routes(rows, _profiles(), policy)
    assert doc.tasks["chat"].primary == "on-prem-a"
    assert doc.tasks["chat"].excluded["cloud-c"] == "off_prem_not_allowed"


def test_fallback_chain_skips_off_prem_for_on_prem_task():
    rows = [
        _row(
            profile="on-prem-a",
            subsystem="agent",
            passed=True,
            cost_usd=0.2,
            metrics={"fabrication_rate": 0.0},
        ),
        _row(
            profile="on-prem-a",
            subsystem="agent",
            case_id="c2",
            passed=True,
            cost_usd=0.2,
            metrics={"fabrication_rate": 0.0},
        ),
        _row(
            profile="on-prem-b",
            subsystem="agent",
            passed=True,
            cost_usd=0.1,
            metrics={"fabrication_rate": 0.0},
        ),
        _row(
            profile="cloud-c",
            subsystem="agent",
            passed=True,
            cost_usd=0.0,
            metrics={"fabrication_rate": 0.0},
        ),
    ]
    policy = RoutingPolicy(
        max_fallbacks=2,
        tasks={"agent": TaskPolicy(on_prem_required=True, min_pass_rate=0.0)},
    )
    doc = build_routes(rows, _profiles(), policy)
    route = doc.tasks["agent"]
    assert route.primary == "on-prem-b"
    assert route.fallbacks == ("on-prem-a",)
    assert route.excluded["cloud-c"] == "off_prem_not_allowed"


def test_ranking_pass_rate_then_cost_then_latency():
    rows = [
        _row(
            profile="on-prem-a",
            subsystem="chat.engine",
            passed=False,
            cost_usd=0.01,
            latency_ms=5,
        ),
        _row(
            profile="on-prem-b",
            subsystem="chat.engine",
            passed=True,
            cost_usd=0.05,
            latency_ms=5,
        ),
        _row(
            profile="cloud-c",
            subsystem="chat.engine",
            passed=True,
            cost_usd=0.02,
            latency_ms=100,
        ),
    ]
    chat_policy = RoutingPolicy(tasks={"chat": TaskPolicy(min_pass_rate=0.0)})
    doc = build_routes(rows, _profiles(), chat_policy)
    assert doc.tasks["chat"].primary == "cloud-c"
    assert doc.tasks["chat"].fallbacks[0] == "on-prem-b"


def test_latest_run_per_profile_subsystem_wins():
    rows = [
        _row(
            profile="on-prem-a",
            subsystem="chat.engine",
            run_id="old",
            timestamp="2026-01-01T00:00:00+00:00",
            passed=False,
        ),
        _row(
            profile="on-prem-a",
            subsystem="chat.engine",
            run_id="new",
            timestamp="2026-02-01T00:00:00+00:00",
            passed=True,
        ),
    ]
    doc = build_routes(rows, _profiles())
    assert doc.tasks["chat"].primary == "on-prem-a"


def _write_routes(
    tmp_path: Path,
    task: str,
    primary: str,
    fallbacks: list[str] | None = None,
) -> Path:
    paths = tmp_path / "routes.yaml"
    data = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_run_ids": ["run-1"],
        "policy": {
            "max_fallbacks": 2,
            "tasks": {
                task: {
                    "on_prem_required": task in {"agent", "intake_extraction"},
                    "max_fabrication_rate": 0.0,
                    "min_pass_rate": 0.5,
                }
            },
        },
        "tasks": {
            task: {
                "primary": primary,
                "fallbacks": fallbacks or [],
            }
        },
    }
    paths.write_text(yaml.safe_dump(data))
    return paths


def test_get_model_for_task_builds_fallback_chain(tmp_path, monkeypatch):
    routes = _write_routes(tmp_path, "chat", "on-prem-a", ["on-prem-b"])
    monkeypatch.setenv("ATHENA_MODEL_ROUTES", str(routes))
    model = get_model_for_task("chat", profiles=_profiles())
    assert model.generate  # noqa: B018 — smoke on protocol surface


def test_get_model_for_task_raises_without_env(monkeypatch):
    monkeypatch.delenv("ATHENA_MODEL_ROUTES", raising=False)
    with pytest.raises(LLMClientError, match="ATHENA_MODEL_ROUTES"):
        get_model_for_task("chat")


def test_get_model_for_task_raises_without_primary(tmp_path, monkeypatch):
    paths = tmp_path / "routes.yaml"
    paths.write_text(yaml.safe_dump({"tasks": {"chat": {"primary": None, "fallbacks": []}}}))
    monkeypatch.setenv("ATHENA_MODEL_ROUTES", str(paths))
    with pytest.raises(LLMClientError, match="no route for task"):
        get_model_for_task("chat", profiles=_profiles())


def test_get_model_for_task_rechecks_on_prem(tmp_path, monkeypatch):
    routes = _write_routes(tmp_path, "agent", "cloud-c")
    monkeypatch.setenv("ATHENA_MODEL_ROUTES", str(routes))
    with pytest.raises(ProfileConfigError, match="requires on-prem"):
        get_model_for_task("agent", profiles=_profiles())


def test_load_routes_strips_generated_header(tmp_path):
    body = yaml.safe_dump({"tasks": {"chat": {"primary": "on-prem-a"}}})
    path = tmp_path / "routes.yaml"
    path.write_text("# GENERATED — review before use\n" + body)
    data = load_routes(path)
    assert data["tasks"]["chat"]["primary"] == "on-prem-a"


def test_legacy_adapter_roundtrip_with_fake_model():
    inner = FakeChatModel([ModelResponse(text="[]")])
    adapter = LegacyClientAdapter(inner)
    assert adapter.complete("prompt", system="sys") == "[]"


def test_route_members_do_not_follow_their_own_offprem_fallbacks(tmp_path, monkeypatch):
    """An on-prem profile may itself allow an off-prem fallback; inside an
    on-prem-required route that chain must not be followed."""
    from secondlook.llm.profiles import ModelProfile
    from secondlook.llm.registry import FallbackChatModel
    from secondlook.llm.routing import get_model_for_task
    from secondlook.llm.types import Capabilities

    profiles = {
        "local": ModelProfile(
            name="local",
            adapter="mock-outline",
            model="mock-outline",
            capabilities=Capabilities(on_prem=True),
            fallback=("cloud",),
            allow_offprem_fallback=True,
        ),
        "cloud": ModelProfile(
            name="cloud", adapter="mock-terse", model="mock-terse", capabilities=Capabilities()
        ),
    }
    routes = tmp_path / "routes.yaml"
    routes.write_text("tasks:\n  intake_extraction:\n    primary: local\n    fallbacks: []\n")
    model = get_model_for_task("intake_extraction", routes_path=routes, profiles=profiles)
    inner = model._inner  # TracingModel wraps the route's model
    assert not isinstance(inner, FallbackChatModel), "profile fallback chain was followed"
    assert inner.capabilities.on_prem is True


def test_routing_module_does_not_import_the_eval_harness():
    import subprocess
    import sys

    code = (
        "import sys; import secondlook.llm.routing; "
        "print('secondlook.harness.sweep' in sys.modules)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env={**__import__("os").environ, "PYTHONPATH": "src"},
    )
    assert out.stdout.strip() == "False"
