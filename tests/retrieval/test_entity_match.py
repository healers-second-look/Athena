from secondlook.retrieval.retrievers import entity_match, entity_match_cypher
from secondlook.retrieval.types import ExpandedQuery

from .fake_graph import FakeGraph

GOOD_ROW = [
    "TP53",
    "p.Arg273His",
    "nilotinib",
    "Leukemia",
    "A",
    "summary text",
    "https://civicdb.org/links/evidence_items/1",
    1,
    "CIViC",
    "2024-01",
    "2024-01-01T00:00:00+00:00",
]
UNCITED_ROW = list(GOOD_ROW)
UNCITED_ROW[6] = None


def test_entity_cypher_uses_transcript_safe_variant_rule():
    query = entity_match_cypher()
    assert "split(v.hgvs_p, ':')[1] IN $variants" in query
    assert "v.name IN $variants" in query
    assert "coalesce(v.hgvs_p, v.name) IN $variants" not in query


def test_entity_match_skips_uncited_rows():
    graph = FakeGraph(rows_by_substring={"split(v.hgvs_p": [GOOD_ROW, UNCITED_ROW]})
    expanded = ExpandedQuery(
        genes=("TP53",),
        variants=("p.Arg273His",),
        disease=None,
        drugs=(),
        free_text=None,
        k=10,
        include_trials=True,
    )
    hits = entity_match(graph, expanded)
    assert len(hits) == 1
    assert hits[0].source_id == "civic:1"
    assert hits[0].citation_url.startswith("https://")


def test_duplicate_rows_for_one_evidence_item_become_one_source():
    """One CIViC item returned once per drug must count once in fusion and
    must not crowd other sources out of the top k."""
    second_drug = list(GOOD_ROW)
    second_drug[2] = "imatinib"
    other = list(GOOD_ROW)
    other[7] = 2
    other[6] = "https://civicdb.org/links/evidence_items/2"
    graph = FakeGraph(rows_by_substring={"split(v.hgvs_p": [GOOD_ROW, second_drug, other]})
    expanded = ExpandedQuery(
        genes=("TP53",),
        variants=(),
        disease=None,
        drugs=(),
        free_text=None,
        k=2,
        include_trials=True,
    )
    hits = entity_match(graph, expanded)
    assert [h.source_id for h in hits] == ["civic:1", "civic:2"]


def test_named_variant_ranks_first_within_a_gene_query():
    generic = list(GOOD_ROW)
    generic[1], generic[7] = "Mutation", 10
    generic[6] = "https://civicdb.org/links/evidence_items/10"
    exact = list(GOOD_ROW)
    exact[1], exact[4], exact[7] = "NP_006209.2:p.Glu542Lys", "B", 11
    exact[6] = "https://civicdb.org/links/evidence_items/11"
    graph = FakeGraph(rows_by_substring={"split(v.hgvs_p": [generic, exact]})
    expanded = ExpandedQuery(
        genes=("PIK3CA",),
        variants=("E542K", "p.E542K", "p.Glu542Lys"),
        disease=None,
        drugs=(),
        free_text=None,
        k=5,
        include_trials=True,
    )
    assert [h.source_id for h in entity_match(graph, expanded)][0] == "civic:11"
