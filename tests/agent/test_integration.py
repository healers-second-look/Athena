"""Live FalkorDB checks for agent retrieval tools."""

import os

import pytest

from secondlook.agent.tools import ToolContext, execute, tool_by_name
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
def test_evidence_search_tp53_r273h(evidence_graph):
    tool = tool_by_name("evidence_search")
    result = execute(
        tool,
        {"variants": ["p.Arg273His"], "k": 10},
        ToolContext(graph=evidence_graph),
    )
    assert result.error is None
    civic = [row for row in result.content["items"] if row["source_id"].startswith("civic:")]
    assert civic
    assert result.source_ids == tuple(row["source_id"] for row in result.content["items"])


@pytest.mark.integration
def test_trial_search_erbb2_breast_cancer(evidence_graph):
    trial_count = evidence_graph.query("MATCH (t:Trial) RETURN count(t)").result_set[0][0]
    if not trial_count:
        pytest.skip("graph has no Trial nodes")
    tool = tool_by_name("trial_search")
    result = execute(
        tool,
        {"genes": ["ERBB2"], "disease": "Breast Cancer", "k": 10},
        ToolContext(graph=evidence_graph),
    )
    assert result.error is None
    nct = [row for row in result.content["items"] if row["source_id"].startswith("nct:")]
    assert nct
