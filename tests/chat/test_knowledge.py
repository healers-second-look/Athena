"""Tests for FalkorDB evidence retrieval (Phase 6). Needs a live graph with
real data -- see issue #109's own reproduction, which is what this pins.
"""

import os

import pytest

from secondlook.chat import knowledge
from secondlook.chat.knowledge import retrieve_evidence_for_turn
from secondlook.tier1.graph_connection import connect_graph


@pytest.fixture(autouse=True)
def _legacy_retrieval_by_default(monkeypatch):
    """These tests describe the legacy Cypher path; a developer shell with
    ATHENA_RETRIEVAL_V2 exported must not silently switch them to v2. Tests
    of the v2 path set the flag themselves."""
    monkeypatch.delenv("ATHENA_RETRIEVAL_V2", raising=False)


class FakeResult:
    def __init__(self, rows: list[list]):
        self.result_set = rows


class FakeGraph:
    def __init__(self, rows: list[list] | None = None):
        self.rows = rows or []
        self.calls: list[tuple[str, dict]] = []

    def query(self, cypher: str, params: dict | None = None):
        self.calls.append((cypher, params or {}))
        return FakeResult(self.rows)


def test_evidence_cypher_filters_before_optional_drug_disease():
    for query in (knowledge._EVIDENCE_BY_ENTITIES, knowledge._EVIDENCE_FOR_CONTEXT):
        assert "MATCH (e:EvidenceItem)-[:SUPPORTS]->(v)" in query
        assert "WHERE e.citation_url IS NOT NULL" in query
        optional_drug = query.index("OPTIONAL MATCH (v)-[:PREDICTS_RESPONSE_TO]")
        citation_guard = query.index("WHERE e.citation_url IS NOT NULL")
        assert citation_guard < optional_drug


def test_retrieve_evidence_skips_rows_without_citation_url():
    rows = [
        [
            "BRAF",
            "V600E",
            "vemurafenib",
            "melanoma",
            "A",
            "summary",
            None,
            99,
        ],
        [
            "BRAF",
            "V600E",
            "vemurafenib",
            "melanoma",
            None,
            "no level",
            "https://civicdb.org/links/evidence_items/1",
            1,
        ],
    ]
    graph = FakeGraph(rows)
    sources = retrieve_evidence_for_turn(
        entities={"genes": ["BRAF"], "variants": []},
        graph=graph,
    )
    assert len(sources) == 1
    assert sources[0]["evidence_level"] is None
    assert sources[0]["citation_url"] == "https://civicdb.org/links/evidence_items/1"


def test_retrieve_evidence_expands_gene_aliases_and_variant_forms():
    graph = FakeGraph(rows=[])
    retrieve_evidence_for_turn(
        entities={"genes": ["HER2"], "variants": ["p.Val600Glu"]},
        graph=graph,
    )
    assert graph.calls
    _cypher, params = graph.calls[0]
    assert "ERBB2" in params["genes"]
    assert "HER2" in params["genes"]
    assert "V600E" in params["variants"]
    assert "p.Val600Glu" in params["variants"]


@pytest.fixture
def evidence_graph():
    """The FalkorDB graph this repo's dev data lives in, per issue #109's
    investigation. Not `secondlook_tier1` -- that one is empty; the real
    CIViC-sourced evidence used for live testing sits under `duplicate`.
    """
    name = os.environ.get("ATHENA_TEST_EVIDENCE_GRAPH", "duplicate")
    try:
        graph = connect_graph(name)
        count = graph.query("MATCH (e:EvidenceItem) RETURN count(e)").result_set[0][0]
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no live FalkorDB with real evidence data reachable: {exc}")
    # A missing graph name answers with zero rows rather than an error, so an
    # absent dataset must skip here instead of failing every assertion below.
    if not count:
        pytest.skip(f"FalkorDB graph {name!r} has no EvidenceItem nodes")
    return graph


@pytest.mark.integration
def test_gene_query_does_not_pull_in_unrelated_genes(evidence_graph):
    """Issue #109: asking about JAK1 overexpression must not also return
    PDGFRB/PDGFRA/CASP8/IL6 sources just because they share the variant
    name "Overexpression". Every returned source's gene must be JAK1.
    """
    sources = retrieve_evidence_for_turn(
        entities={"genes": ["JAK1"], "variants": ["Overexpression"]},
        graph=evidence_graph,
    )
    assert sources, "expected at least one real JAK1 source in the dev dataset"
    unrelated = [s["gene"] for s in sources if s["gene"] != "JAK1"]
    assert not unrelated, f"pulled in unrelated genes: {unrelated}"


@pytest.mark.integration
def test_bare_variant_with_no_gene_still_falls_back_to_variant_match(evidence_graph):
    """The fallback this fix must not break: a variant token with no
    recognized gene (e.g. a bare HGVS string) should still search by
    variant name.
    """
    sources = retrieve_evidence_for_turn(
        entities={"genes": [], "variants": ["NP_000537.3:p.Arg273His"]},
        graph=evidence_graph,
    )
    assert sources, "expected the bare-variant fallback to still find TP53's own variant"
    assert all(s["gene"] == "TP53" for s in sources)


def test_variant_fallback_compares_protein_part_of_hgvs_p():
    """CIViC's hgvs_p carries a transcript prefix, so the variant-only
    fallback must also compare the protein part on its own."""
    query = knowledge._EVIDENCE_BY_ENTITIES
    assert "split(v.hgvs_p, ':')[1] IN $variants" in query
    assert "v.name IN $variants" in query
    assert "coalesce(v.hgvs_p, v.name) IN $variants" not in query


@pytest.mark.integration
@pytest.mark.parametrize("token", ["R273H", "p.R273H", "p.Arg273His"])
def test_short_and_long_variant_forms_find_transcript_prefixed_variant(evidence_graph, token):
    """TP53 R273H is stored as NP_000537.3:p.Arg273His; every common way of
    writing it must still reach its evidence."""
    sources = retrieve_evidence_for_turn(
        entities={"genes": [], "variants": [token]}, graph=evidence_graph
    )
    assert sources, f"{token} found no evidence"
    assert all(s["gene"] == "TP53" for s in sources)
