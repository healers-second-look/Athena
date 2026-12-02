"""Offline tests for retrieval_eval scoring."""

from __future__ import annotations

from secondlook.harness.retrieval_eval import (
    RetrievalEvalReport,
    run_retrieval_eval,
    score_case,
)


def test_score_case_perfect_recall_and_mrr():
    scored = score_case(["civic:1", "civic:2", "noise"], ["civic:1", "civic:2"], k=3)
    assert scored["recall_at_k"] == 1.0
    assert scored["mrr"] == 1.0
    assert scored["hit"] is True
    assert scored["skipped"] is False


def test_score_case_partial_recall():
    scored = score_case(["noise", "civic:2"], ["civic:1", "civic:2"], k=2)
    assert scored["recall_at_k"] == 0.5
    assert scored["mrr"] == 0.5
    assert scored["hit"] is True


def test_score_case_no_hit():
    scored = score_case(["civic:9"], ["civic:1"], k=5)
    assert scored["recall_at_k"] == 0.0
    assert scored["mrr"] == 0.0
    assert scored["hit"] is False


def test_score_case_skips_empty_expected():
    scored = score_case(["civic:1"], [], k=5)
    assert scored["skipped"] is True


def test_score_case_deduplicates_retrieved_ids():
    scored = score_case(["civic:1", "civic:1", "civic:2"], ["civic:1", "civic:2"], k=3)
    assert scored["recall_at_k"] == 1.0
    assert scored["mrr"] == 1.0


def test_run_retrieval_eval_macro_averages():
    cases = [
        {
            "id": "a",
            "query": {"genes": [], "variants": [], "k": 10},
            "expected_source_ids": ["civic:1"],
        },
        {
            "id": "b",
            "query": {"genes": [], "variants": [], "k": 10},
            "expected_source_ids": [],
        },
    ]

    def fn(_query):
        return ["civic:1", "other"]

    report = run_retrieval_eval(cases, fn, retriever="mock")
    assert isinstance(report, RetrievalEvalReport)
    assert report.skipped_count == 1
    assert report.macro_recall_at_10 == 1.0
    assert report.hit_rate == 1.0
