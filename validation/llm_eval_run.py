#!/usr/bin/env python
"""Run held-out LLM eval sets and write an auditable results table.

Mirrors `validation/run_gold_standard.py`: pre-committed thresholds live
in the adapters; this script only runs and reports.

Usage::

    python validation/llm_eval_run.py
    python validation/llm_eval_run.py --subsystem synthesis
    python validation/llm_eval_run.py --subsystem synthesis --grounded-comparison
    python validation/llm_eval_run.py --subsystem criteria_extraction
    python validation/llm_eval_run.py --subsystem intake
    python validation/llm_eval_run.py --subsystem citation_acceptance

    # issue #122: run against the MVP cancer type's vocabulary (issue #121)
    # instead of (or alongside) the general NSCLC/melanoma/mastocytosis set --
    # useful when validating a new backend (e.g. a self-hosted model) against
    # the actual vocabulary the MVP demo will use, per that issue's own
    # dependency note.
    python validation/llm_eval_run.py --subsystem synthesis --cases breast_cancer
    python validation/llm_eval_run.py --subsystem synthesis --cases both

Output: `validation/llm_eval_results.md`

Exit status is 0 only when every `EvalResult.verdict` is PASS (and, with
`--grounded-comparison`, when the grounded result is PASS).
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "tests"))

from harness.eval_sets.synthesis import SYNTHESIS_EVAL_CASES  # noqa: E402
from harness.eval_sets.synthesis_breast_cancer import (  # noqa: E402
    SYNTHESIS_BREAST_CANCER_EVAL_CASES,
)

from secondlook.harness.adapters.citation_acceptance import (  # noqa: E402
    evaluate_citation_acceptance,
)
from secondlook.harness.adapters.criteria_extraction import (  # noqa: E402
    evaluate_existing_corpus,
)
from secondlook.harness.adapters.intake import (  # noqa: E402
    evaluate_eval_set as evaluate_intake_eval_set,
)
from secondlook.harness.adapters.synthesis import (  # noqa: E402
    SYNTHESIS_PROMPT_TEMPLATE_ID,
    SYNTHESIS_SUBSYSTEM,
    SYNTHESIS_THRESHOLD,
    grounded_completion_fn,
    score_synthesis,
    ungrounded_completion_fn,
)
from secondlook.harness.llm_eval import (  # noqa: E402
    EvalResult,
    GroundingComparison,
    render_markdown,
    run_eval_set,
    run_grounded_vs_ungrounded,
)
from secondlook.harness.retrieval_eval import (  # noqa: E402
    render_markdown as render_retrieval_markdown,
)
from secondlook.harness.retrieval_eval import (  # noqa: E402
    run_retrieval_eval,
)
from secondlook.harness.sweep import render_matrix, run_sweep  # noqa: E402
from secondlook.synthesis.llm_client import get_llm_client  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

RESULTS_PATH = REPO_ROOT / "validation" / "llm_eval_results.md"
RETRIEVAL_RESULTS_PATH = REPO_ROOT / "validation" / "retrieval_eval_results.md"
RETRIEVAL_GOLD_PATH = REPO_ROOT / "tests" / "harness" / "eval_sets" / "retrieval_gold.yaml"
SWEEP_RESULTS_DIR = REPO_ROOT / "validation" / "results"


def run_criteria_extraction() -> EvalResult:
    return evaluate_existing_corpus()


#: Maps the CLI's --cases value to (label, cases). label is folded into
#: the reported subsystem name so validation/llm_eval_results.md stays
#: self-documenting about which vocabulary a given run actually used --
#: an auditable report that doesn't say what it evaluated is not
#: auditable.
_CASE_SETS: dict[str, tuple[str, list]] = {
    "general": ("", SYNTHESIS_EVAL_CASES),
    "breast_cancer": (" (breast_cancer eval set)", SYNTHESIS_BREAST_CANCER_EVAL_CASES),
}


def run_synthesis_eval(cases_key: str = "general") -> EvalResult:
    client = get_llm_client()
    if client is None:
        raise RuntimeError(
            "synthesis eval needs a configured LLM client "
            "(ATHENA_LLM_ENABLED is off, or provider config is missing)"
        )
    label, cases = _CASE_SETS[cases_key]
    return run_eval_set(
        cases,
        subsystem=SYNTHESIS_SUBSYSTEM + label,
        prompt_template_id=SYNTHESIS_PROMPT_TEMPLATE_ID,
        completion_fn=grounded_completion_fn(llm_client=client),
        score_fn=score_synthesis,
        threshold=SYNTHESIS_THRESHOLD,
    )


def run_synthesis_comparison(cases_key: str = "general") -> GroundingComparison:
    client = get_llm_client()
    if client is None:
        raise RuntimeError(
            "synthesis grounding comparison needs a configured LLM client "
            "(ATHENA_LLM_ENABLED is off, or provider config is missing)"
        )
    label, cases = _CASE_SETS[cases_key]
    return run_grounded_vs_ungrounded(
        cases,
        subsystem=SYNTHESIS_SUBSYSTEM + label,
        prompt_template_id=SYNTHESIS_PROMPT_TEMPLATE_ID,
        grounded_completion_fn=grounded_completion_fn(llm_client=client),
        ungrounded_completion_fn=ungrounded_completion_fn(llm_client=client),
        score_fn=score_synthesis,
        threshold=SYNTHESIS_THRESHOLD,
    )


def run_intake_eval() -> EvalResult:
    client = get_llm_client()
    if client is None:
        raise RuntimeError(
            "intake eval needs a configured LLM client "
            "(ATHENA_LLM_ENABLED is off, or provider config is missing)"
        )
    return evaluate_intake_eval_set(llm_client=client)


def _load_retrieval_gold() -> tuple[dict, list[dict]]:
    if yaml is None:
        raise RuntimeError("PyYAML is required for retrieval eval")
    if not RETRIEVAL_GOLD_PATH.is_file():
        raise RuntimeError(f"retrieval gold set not found at {RETRIEVAL_GOLD_PATH}")
    payload = yaml.safe_load(RETRIEVAL_GOLD_PATH.read_text())
    cases = list(payload.get("cases") or [])
    return payload, cases


def _v2_retrieve_fn(graph):
    from secondlook.retrieval import RetrievalQuery, retrieve

    def fn(query_dict: dict) -> list[str]:
        result = retrieve(
            RetrievalQuery(
                genes=tuple(query_dict.get("genes") or []),
                variants=tuple(query_dict.get("variants") or []),
                disease=query_dict.get("disease"),
                k=int(query_dict.get("k", 10)),
                include_trials=bool(query_dict.get("include_trials", False)),
            ),
            graph=graph,
        )
        return [item.source_id for item in result.evidence]

    return fn


def _chat_v1_retrieve_fn(graph):
    from secondlook.chat.knowledge import retrieve_evidence_for_turn

    def fn(query_dict: dict) -> list[str]:
        sources = retrieve_evidence_for_turn(
            entities={
                "genes": list(query_dict.get("genes") or []),
                "variants": list(query_dict.get("variants") or []),
            },
            limit=int(query_dict.get("k", 10)),
            graph=graph,
        )
        ids: list[str] = []
        for source in sources:
            sid = source.get("source_id")
            if sid:
                ids.append(str(sid))
                continue
            civic = source.get("id")
            if civic:
                ids.append(str(civic))
                continue
            url = source.get("citation_url")
            if url:
                ids.append(str(url))
        return ids

    return fn


def run_retrieval_eval_suite(*, graph_name: str, retriever: str) -> int:
    from secondlook.tier1.graph_connection import connect_graph

    payload, cases = _load_retrieval_gold()
    graph = connect_graph(graph_name)
    provenance = (
        f"Run at: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"Graph: `{graph_name}`",
        f"Gold graph field: `{payload.get('graph', 'unknown')}`",
    )
    reports = []
    choices = ["v2", "chat_v1"] if retriever == "both" else [retriever]
    for name in choices:
        fn = _v2_retrieve_fn(graph) if name == "v2" else _chat_v1_retrieve_fn(graph)
        reports.append(run_retrieval_eval(cases, fn, retriever=name))
    RETRIEVAL_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RETRIEVAL_RESULTS_PATH.write_text(
        render_retrieval_markdown(
            reports,
            graph=graph_name,
            gold_path=str(RETRIEVAL_GOLD_PATH.relative_to(REPO_ROOT)),
            provenance=provenance,
        )
    )
    print(f"Wrote {RETRIEVAL_RESULTS_PATH}")
    for report in reports:
        print(
            f"{report.retriever}: recall@10={report.macro_recall_at_10:.1%} "
            f"MRR={report.macro_mrr:.3f} hit={report.hit_rate:.1%}"
        )
    return 0


def run_citation_acceptance_eval() -> EvalResult:
    client = get_llm_client()
    if client is None:
        raise RuntimeError(
            "citation-acceptance eval needs a configured LLM client "
            "(ATHENA_LLM_ENABLED is off, or provider config is missing)"
        )
    return evaluate_citation_acceptance(llm_client=client)


def run_profile_sweep(
    *,
    profiles: list[str],
    subsystems: list[str],
    graph_name: str,
    cache_path: str | None,
) -> int:
    from secondlook.llm.cache import ResponseCache
    from secondlook.tier1.graph_connection import connect_graph

    cache = ResponseCache(cache_path) if cache_path else None
    graph = connect_graph(graph_name) if "agent" in subsystems else None
    sweep = run_sweep(
        profiles,
        subsystems,
        results_dir=SWEEP_RESULTS_DIR,
        graph=graph,
        cache=cache,
    )
    matrix = render_matrix(sweep.rows)
    matrix_path = SWEEP_RESULTS_DIR / f"matrix_{sweep.run_id}.md"
    latest_path = SWEEP_RESULTS_DIR / "latest_matrix.md"
    SWEEP_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    matrix_path.write_text(matrix)
    latest_path.write_text(matrix)
    print(f"Wrote {sweep.results_path} ({len(sweep.rows)} row(s))")
    print(f"Wrote {matrix_path}")
    print(f"Wrote {latest_path}")
    print("")
    print(matrix)
    return 0


def _run_provenance() -> tuple[str, ...]:
    """What actually answered, so a recorded rate can be reproduced.

    Reads the same env vars `get_llm_client()` does. The endpoint URL is
    recorded but the API key never is.
    """
    enabled = os.environ.get("ATHENA_LLM_ENABLED", "").strip().lower() in {"1", "true", "yes"}
    if not enabled:
        return (
            f"Run at: {datetime.now(UTC).isoformat(timespec='seconds')}",
            "Backend: **none — offline mock/template path** "
            "(ATHENA_LLM_ENABLED is not set). These rates do not describe "
            "any served model.",
        )
    return (
        f"Run at: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"Provider: `{os.environ.get('ATHENA_LLM_PROVIDER') or 'anthropic'}`",
        f"Model (`ATHENA_LLM_MODEL`): `{os.environ.get('ATHENA_LLM_MODEL') or 'unset'}`",
        f"Endpoint: `{os.environ.get('ATHENA_LLM_BASE_URL') or 'provider default'}`",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--subsystem",
        choices=[
            "synthesis",
            "criteria_extraction",
            "intake",
            "citation_acceptance",
            "retrieval",
            "all",
        ],
        default="all",
    )
    parser.add_argument(
        "--graph",
        default=os.environ.get("FALKORDB_GRAPH_NAME", "secondlook_tier1"),
        help="FalkorDB graph for --subsystem retrieval",
    )
    parser.add_argument(
        "--retriever",
        choices=["v2", "chat_v1", "both"],
        default="both",
        help="retriever implementation for --subsystem retrieval",
    )
    parser.add_argument(
        "--grounded-comparison",
        action="store_true",
        help="run synthesis with and without retrieval (synthesis only)",
    )
    parser.add_argument(
        "--cases",
        choices=["general", "breast_cancer", "both"],
        default="general",
        help=(
            "which eval-case set(s) to run for --subsystem synthesis "
            "(synthesis only; ignored for other subsystems). 'general' is "
            "the existing NSCLC/melanoma/mastocytosis set; 'breast_cancer' "
            "is issue #121's MVP cancer type; 'both' runs each separately "
            "and reports both."
        ),
    )
    parser.add_argument(
        "--profiles",
        default=None,
        help="comma-separated model profile names; when set, runs multi-profile sweep",
    )
    parser.add_argument(
        "--subsystems",
        default=None,
        help=(
            "comma-separated subsystems for --profiles sweep "
            "(synthesis,citation_acceptance,intake,ingest_text,ingest_vision,"
            "chat_citation,agent)"
        ),
    )
    parser.add_argument(
        "--cache",
        default=None,
        help="ResponseCache JSONL path for sweep replay",
    )
    args = parser.parse_args(argv)

    if args.profiles:
        profile_list = [p.strip() for p in args.profiles.split(",") if p.strip()]
        if not profile_list:
            print("error: --profiles requires at least one profile name", file=sys.stderr)
            return 2
        default_subsystems = [
            "synthesis",
            "citation_acceptance",
            "intake",
            "chat_citation",
            "agent",
        ]
        if args.subsystems:
            subsystem_list = [s.strip() for s in args.subsystems.split(",") if s.strip()]
        else:
            subsystem_list = default_subsystems
        try:
            return run_profile_sweep(
                profiles=profile_list,
                subsystems=subsystem_list,
                graph_name=args.graph,
                cache_path=args.cache,
            )
        except FileExistsError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.subsystem == "retrieval":
        try:
            return run_retrieval_eval_suite(graph_name=args.graph, retriever=args.retriever)
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.grounded_comparison and args.subsystem in {
        "criteria_extraction",
        "intake",
        "citation_acceptance",
    }:
        print(
            f"error: --grounded-comparison is not valid with "
            f"--subsystem {args.subsystem}. {args.subsystem} has no "
            "ungrounded variant by design, not by omission.",
            file=sys.stderr,
        )
        return 2

    cases_keys = ["general", "breast_cancer"] if args.cases == "both" else [args.cases]

    results: list[EvalResult] = []
    comparisons: list[GroundingComparison] = []

    try:
        if args.subsystem in {"synthesis", "all"}:
            for cases_key in cases_keys:
                if args.grounded_comparison:
                    comparison = run_synthesis_comparison(cases_key)
                    comparisons.append(comparison)
                    results.append(comparison.grounded)
                else:
                    results.append(run_synthesis_eval(cases_key))
        if args.subsystem in {"criteria_extraction", "all"}:
            results.append(run_criteria_extraction())
        if args.subsystem in {"intake", "all"}:
            results.append(run_intake_eval())
        if args.subsystem in {"citation_acceptance", "all"}:
            results.append(run_citation_acceptance_eval())
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        render_markdown(
            results,
            comparisons=tuple(comparisons),
            provenance=_run_provenance(),
        )
    )
    print(f"Wrote {RESULTS_PATH}")
    for result in results:
        print(f"{result.subsystem}: {result.verdict} ({result.pass_rate:.0%})")
    for comparison in comparisons:
        print(f"grounding delta ({comparison.subsystem}): " f"{comparison.pass_rate_delta:+.0%}")

    blocked = any(result.verdict != "PASS" for result in results)
    if any(comparison.grounded.verdict != "PASS" for comparison in comparisons):
        blocked = True
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
