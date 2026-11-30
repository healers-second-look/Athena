"""Integration retrieval eval against the checked-in gold set."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from secondlook.harness.retrieval_eval import run_retrieval_eval
from secondlook.retrieval import RetrievalQuery, retrieve
from secondlook.tier1.graph_connection import connect_graph

GOLD_PATH = Path(__file__).resolve().parent / "eval_sets" / "retrieval_gold.yaml"


@pytest.fixture
def evidence_graph():
    name = os.environ.get("ATHENA_TEST_EVIDENCE_GRAPH", "harness_check")
    try:
        graph = connect_graph(name)
        count = graph.query("MATCH (e:EvidenceItem) RETURN count(e)").result_set[0][0]
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no live FalkorDB graph for retrieval eval: {exc}")
    if not count:
        pytest.skip(f"graph {name!r} has no EvidenceItem nodes")
    return graph


@pytest.mark.integration
def test_v2_retriever_meets_recall_on_gold_set(evidence_graph):
    if not GOLD_PATH.is_file():
        pytest.skip("retrieval_gold.yaml not generated")
    payload = yaml.safe_load(GOLD_PATH.read_text())
    cases = list(payload.get("cases") or [])

    def fn(query_dict: dict) -> list[str]:
        result = retrieve(
            RetrievalQuery(
                genes=tuple(query_dict.get("genes") or []),
                variants=tuple(query_dict.get("variants") or []),
                disease=query_dict.get("disease"),
                k=int(query_dict.get("k", 10)),
                include_trials=bool(query_dict.get("include_trials", False)),
            ),
            graph=evidence_graph,
        )
        return [item.source_id for item in result.evidence]

    report = run_retrieval_eval(cases, fn, retriever="v2")
    assert (
        report.macro_recall_at_10 >= 0.8
    ), f"macro recall@10 {report.macro_recall_at_10:.1%} below 0.8"
