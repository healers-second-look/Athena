from secondlook.retrieval.fusion import apply_prior, reciprocal_rank_fusion
from secondlook.retrieval.types import Evidence


def _item(source_id: str, level: str | None = None) -> Evidence:
    return Evidence(
        source_id=source_id,
        kind="evidence_item",
        title=source_id,
        text="text",
        citation_url="https://example.com",
        evidence_level=level,
        gene="G",
        variant="V",
        disease=None,
        drug=None,
        provenance={
            "source": "CIViC",
            "source_version": "1",
            "retrieved_at": "2024-01-01T00:00:00Z",
        },
        retrievers=("entity_match",),
        scores={"entity_match": 1.0 / 61},
        score=1.0 / 61,
        path=(),
    )


def test_rrf_double_retriever_outranks_single():
    a = _item("civic:1")
    b = _item("civic:2")
    fused = reciprocal_rank_fusion(
        {
            "entity_match": [a, b],
            "neighbour_expansion": [a],
        }
    )
    by_id = {e.source_id: e for e in fused}
    assert by_id["civic:1"].score > by_id["civic:2"].score
    assert set(by_id["civic:1"].retrievers) == {"entity_match", "neighbour_expansion"}


def test_rrf_tie_breaks_on_source_id():
    one = _item("civic:2")
    two = _item("civic:1")
    fused = reciprocal_rank_fusion({"entity_match": [one], "relaxed_match": [two]})
    assert fused[0].score == fused[1].score
    assert fused[0].source_id == "civic:1"
    assert fused[1].source_id == "civic:2"


def test_prior_orders_evidence_levels_with_equal_rrf():
    base_score = 0.05
    items = [
        Evidence(
            source_id="civic:C",
            kind="evidence_item",
            title="c",
            text="",
            citation_url="https://example.com/c",
            evidence_level="C",
            gene=None,
            variant=None,
            disease=None,
            drug=None,
            provenance={},
            retrievers=(),
            scores={},
            score=base_score,
            path=(),
        ),
        Evidence(
            source_id="civic:A",
            kind="evidence_item",
            title="a",
            text="",
            citation_url="https://example.com/a",
            evidence_level="A",
            gene=None,
            variant=None,
            disease=None,
            drug=None,
            provenance={},
            retrievers=(),
            scores={},
            score=base_score,
            path=(),
        ),
        Evidence(
            source_id="civic:none",
            kind="evidence_item",
            title="n",
            text="",
            citation_url="https://example.com/n",
            evidence_level=None,
            gene=None,
            variant=None,
            disease=None,
            drug=None,
            provenance={},
            retrievers=(),
            scores={},
            score=base_score,
            path=(),
        ),
    ]
    ranked = apply_prior(items)
    ids = [e.source_id for e in ranked]
    assert ids.index("civic:A") < ids.index("civic:C") < ids.index("civic:none")
    none_item = next(e for e in ranked if e.source_id == "civic:none")
    assert none_item.evidence_level is None
