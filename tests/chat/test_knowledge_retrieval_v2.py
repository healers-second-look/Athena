"""Tests for ATHENA_RETRIEVAL_V2 delegation in retrieve_evidence_for_turn."""

from __future__ import annotations

import pytest

from secondlook.chat.knowledge import retrieve_evidence_for_turn
from secondlook.retrieval.types import Evidence


class RecordingGraph:
    def __init__(self, evidence: list[Evidence]):
        self.evidence = evidence

    def query(self, *_args, **_kwargs):
        raise AssertionError("v2 path must not run legacy Cypher when retrieve is patched")


def _evidence(civic_id: int, *, gene: str = "TP53", variant: str = "R273H") -> Evidence:
    return Evidence(
        source_id=f"civic:{civic_id}",
        kind="evidence_item",
        title=f"{gene} {variant}",
        text="summary",
        citation_url=f"https://civicdb.org/links/evidence_items/{civic_id}",
        evidence_level="B",
        gene=gene,
        variant=variant,
        disease="sarcoma",
        drug=None,
        provenance={},
        score=1.0,
    )


def test_v2_maps_evidence_to_legacy_source_shape(monkeypatch):
    from secondlook import retrieval as retrieval_pkg

    items = [_evidence(10), _evidence(11)]

    def fake_retrieve(query, *, graph=None, reranker=None):
        assert set(query.genes) == {"ERBB2", "HER2"}
        assert query.variants == ("R273H", "p.R273H", "p.Arg273His")
        assert query.include_trials is False
        assert query.k == 4
        from secondlook.retrieval.types import RetrievalResult

        return RetrievalResult(evidence=items, skipped={}, query_expansion={})

    monkeypatch.setenv("ATHENA_RETRIEVAL_V2", "true")
    monkeypatch.setattr(retrieval_pkg, "retrieve", fake_retrieve)
    graph = RecordingGraph(items)
    sources = retrieve_evidence_for_turn(
        entities={"genes": ["HER2"], "variants": ["R273H"]},
        limit=4,
        graph=graph,
    )
    assert len(sources) == 2
    first = sources[0]
    assert first["citation_index"] == 1
    assert first["title"] == "TP53 R273H"
    assert first["evidence_level"] == "B"
    assert first["pmid"] == "10"
    assert first["source_id"] == "civic:10"
    assert first["id"] == "civic:10"
    assert sources[1]["citation_index"] == 2


def test_v2_context_gene_only(monkeypatch):
    from secondlook import retrieval as retrieval_pkg

    def fake_retrieve(query, *, graph=None, reranker=None):
        assert query.genes == ("ESR1",)
        assert query.variants == ()
        from secondlook.retrieval.types import RetrievalResult

        return RetrievalResult(
            evidence=[_evidence(5, gene="ESR1", variant="Y537S")],
            skipped={},
            query_expansion={},
        )

    monkeypatch.setenv("ATHENA_RETRIEVAL_V2", "1")
    monkeypatch.setattr(retrieval_pkg, "retrieve", fake_retrieve)
    sources = retrieve_evidence_for_turn(
        entities={"genes": [], "variants": []},
        context_id="gene:ESR1",
        graph=RecordingGraph([]),
    )
    assert sources and sources[0]["gene"] == "ESR1"


def test_v2_flag_off_uses_legacy_cypher(monkeypatch):
    class FakeGraph:
        def __init__(self):
            self.called = False

        def query(self, _cypher, _params=None):
            self.called = True
            from tests.chat.test_knowledge import FakeResult

            return FakeResult([])

    monkeypatch.delenv("ATHENA_RETRIEVAL_V2", raising=False)
    graph = FakeGraph()
    sources = retrieve_evidence_for_turn(
        entities={"genes": ["BRAF"], "variants": []},
        graph=graph,
    )
    assert sources == []
    assert graph.called is True


@pytest.mark.parametrize("flag", ["", "0", "false"])
def test_v2_flag_not_truthy_keeps_legacy(monkeypatch, flag):
    class FakeGraph:
        called = 0

        def query(self, *_a, **_k):
            type(self).called += 1
            from tests.chat.test_knowledge import FakeResult

            return FakeResult([])

    monkeypatch.setenv("ATHENA_RETRIEVAL_V2", flag)
    retrieve_evidence_for_turn(entities={"genes": ["KRAS"], "variants": []}, graph=FakeGraph())
    assert FakeGraph.called >= 1
