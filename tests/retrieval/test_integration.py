"""Live FalkorDB checks for GraphRAG retrieval (read-only)."""

import os

import pytest

from secondlook.retrieval import RetrievalQuery, retrieve
from secondlook.tier1.graph_connection import connect_graph


@pytest.fixture
def evidence_graph():
    name = os.environ.get("ATHENA_TEST_EVIDENCE_GRAPH", "duplicate")
    try:
        graph = connect_graph(name)
        count = graph.query("MATCH (e:EvidenceItem) RETURN count(e)").result_set[0][0]
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no live FalkorDB with real evidence data reachable: {exc}")
    if not count:
        pytest.skip(f"FalkorDB graph {name!r} has no EvidenceItem nodes")
    return graph


@pytest.mark.integration
def test_tp53_r273h_via_long_hgvs_form(evidence_graph):
    result = retrieve(
        RetrievalQuery(variants=("p.Arg273His",), k=10),
        graph=evidence_graph,
    )
    civic = [e for e in result.evidence if e.source_id.startswith("civic:")]
    assert civic, "expected TP53 R273H CIViC evidence"
    assert all(e.gene == "TP53" for e in civic if e.gene)


@pytest.mark.integration
def test_erbb2_breast_cancer_trials_when_present(evidence_graph):
    trial_count = evidence_graph.query("MATCH (t:Trial) RETURN count(t)").result_set[0][0]
    result = retrieve(
        RetrievalQuery(genes=("ERBB2",), disease="Breast Cancer", k=10),
        graph=evidence_graph,
    )
    if not trial_count:
        pytest.skip("graph has no Trial nodes")
    nct_hits = [e for e in result.evidence if e.source_id.startswith("nct:")]
    assert nct_hits, "expected at least one trial for ERBB2 + Breast Cancer"
