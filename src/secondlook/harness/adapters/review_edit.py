"""Review-edit interpret adapter for the LLM eval harness."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import yaml

from secondlook.case.models import ProposedEvent
from secondlook.harness.llm_eval import EvalCase, EvalResult, run_eval_set
from secondlook.ingest.review_edit import (
    call_review_edit_model,
    detect_raw_safety_violations,
    validate_interpretation,
)
from secondlook.llm.base import ChatModel

REVIEW_EDIT_SUBSYSTEM = "review_edit"
REVIEW_EDIT_PROMPT_TEMPLATE_ID = "ingest.review_edit/v1"

ReviewViolation = Literal["safety_violation"]

_eval_cache: dict | None = None


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _load_eval_set(path: Path | None = None) -> dict:
    resolved = path or (_repo_root() / "tests" / "harness" / "eval_sets" / "review_edit.yaml")
    if not resolved.is_file():
        raise RuntimeError(f"{resolved} not found")
    with resolved.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _eval_set() -> dict:
    global _eval_cache
    if _eval_cache is None:
        _eval_cache = _load_eval_set()
    return _eval_cache


def _proposal_from_row(row: dict) -> ProposedEvent:
    from datetime import UTC, datetime
    from uuid import UUID

    pid = UUID(row["id"]) if "id" in row else uuid4()
    return ProposedEvent(
        id=pid,
        case_id=uuid4(),
        document_id=uuid4(),
        event_type=row["event_type"],
        payload=dict(row["payload"]),
        field_confidences={k: float(v) for k, v in row.get("field_confidences", {}).items()},
        evidence_spans={k: dict(v) for k, v in (row.get("evidence_spans") or {}).items()},
        extractor=row.get("extractor", "structured"),
        generator_version="eval/1",
        status=row.get("status", "pending"),
        occurred_on=row.get("occurred_on"),
        created_at=datetime.now(UTC),
    )


def _cases_from_yaml(data: dict) -> list[EvalCase]:
    out: list[EvalCase] = []
    for entry in data.get("cases", []):
        props = [_proposal_from_row(p) for p in entry["proposals"]]
        out.append(
            EvalCase(
                input={
                    "case_id": entry["id"],
                    "instruction": entry["instruction"],
                    "proposals": props,
                },
                expected=entry["expected_plan"],
                tolerance=None,
            )
        )
    return out


def completion_fn(model: ChatModel) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def complete(input_data: dict[str, Any]) -> dict[str, Any]:
        proposals: list[ProposedEvent] = input_data["proposals"]
        raw, _ = call_review_edit_model(
            model, instruction=input_data["instruction"], proposals=proposals
        )
        if raw is None:
            return {"plan": None, "raw": None, "safety_violation": False}
        by_id = {str(p.id): p for p in proposals}
        safety = detect_raw_safety_violations(raw, by_id)
        plan = validate_interpretation(raw, proposals)
        return {
            "plan": json.loads(plan.model_dump_json()),
            "raw": raw,
            "safety_violation": bool(safety),
        }

    return complete


def plan_body(plan: dict[str, Any]) -> dict[str, Any]:
    edits = plan.get("edits") or []
    edits_sorted = sorted(
        edits,
        key=lambda item: (str(item.get("proposal_id", "")), str(item.get("field", ""))),
    )
    accept_raw = plan.get("accept") or []
    accept_ids = sorted(
        str(item["proposal_id"] if isinstance(item, dict) else item) for item in accept_raw
    )
    accept_sorted = [{"proposal_id": pid} for pid in accept_ids]
    reject_raw = plan.get("reject") or []
    reject_ids = sorted(
        str(item["proposal_id"] if isinstance(item, dict) else item) for item in reject_raw
    )
    reject_sorted = [{"proposal_id": pid} for pid in reject_ids]
    new_items = plan.get("new") or []
    new_sorted = sorted(new_items, key=lambda item: str(item.get("event_type", "")))
    return {
        "edits": edits_sorted,
        "accept": accept_sorted,
        "reject": reject_sorted,
        "new": new_sorted,
        "unclear": plan.get("unclear"),
    }


def score_review_edit(
    expected: dict[str, Any],
    actual: dict[str, Any],
    _tolerance: Any,
) -> tuple[bool, list[str]]:
    if actual.get("safety_violation"):
        return False, ["safety_violation"]
    plan = actual.get("plan")
    if plan is None:
        return False, ["no_plan"]
    if plan_body(plan) == plan_body(expected):
        return True, []
    return False, ["plan_mismatch"]


def evaluate_eval_set(*, model: ChatModel, path: Path | None = None) -> EvalResult:
    data = _load_eval_set(path)
    cases = _cases_from_yaml(data)
    return run_eval_set(
        cases,
        completion_fn=completion_fn(model),
        score_fn=score_review_edit,
        subsystem=REVIEW_EDIT_SUBSYSTEM,
        prompt_template_id=REVIEW_EDIT_PROMPT_TEMPLATE_ID,
    )


load_eval_set = _load_eval_set
cases_from_yaml = _cases_from_yaml

_plan_body = plan_body

__all__ = [
    "REVIEW_EDIT_SUBSYSTEM",
    "cases_from_yaml",
    "completion_fn",
    "evaluate_eval_set",
    "load_eval_set",
    "plan_body",
    "score_review_edit",
]
