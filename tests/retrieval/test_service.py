from secondlook.retrieval import RetrievalQuery, retrieve
from secondlook.retrieval.retrievers import neighbour_expansion
from secondlook.retrieval.types import ExpandedQuery

from .fake_graph import FakeGraph

ENTITY_ROW = [
    "ERBB2",
    "Amplification",
    None,
    "Breast Cancer",
    "B",
    "HER2 amp summary",
    "https://civicdb.org/links/evidence_items/42",
    42,
    "CIViC",
    "1",
    "2024-01-01T00:00:00Z",
]

TRIAL_ROW = [
    "NCT00001234",
    "HER2-targeted study",
    "RECRUITING",
    "Phase 2",
    "https://clinicaltrials.gov/study/NCT00001234",
    "ClinicalTrials.gov",
    "1",
    "2024-02-01T00:00:00Z",
    "2024-03-01",
    "ERBB2",
    "Breast Cancer",
    0,
]


def test_neighbour_expansion_returns_trial_with_nct_source_id():
    graph = FakeGraph(rows_by_substring={"TARGETS_BIOMARKER": [TRIAL_ROW]})
    expanded = ExpandedQuery(
        genes=("ERBB2",),
        variants=(),
        disease="breast cancer",
        drugs=(),
        free_text=None,
        k=5,
        include_trials=True,
    )
    hits = neighbour_expansion(graph, expanded, civic_ids=())
    assert len(hits) == 1
    assert hits[0].kind == "trial"
    assert hits[0].source_id == "nct:NCT00001234"


def test_include_trials_false_skips_trial_queries():
    graph = FakeGraph(rows_by_substring={"TARGETS_BIOMARKER": [TRIAL_ROW]})
    expanded = ExpandedQuery(
        genes=("ERBB2",),
        variants=(),
        disease=None,
        drugs=(),
        free_text=None,
        k=5,
        include_trials=False,
    )
    hits = neighbour_expansion(graph, expanded, civic_ids=())
    assert hits == []
    assert not any("TARGETS_BIOMARKER" in c[0] for c in graph.calls)


def test_semantic_unavailable_is_skipped():
    graph = FakeGraph(rows_by_substring={"split(v.hgvs_p": []})
    result = retrieve(
        RetrievalQuery(genes=("BRAF",), free_text="BRAF inhibitor"),
        graph=graph,
    )
    assert "semantic" in result.skipped
    assert "sentence-transformers" in result.skipped["semantic"].lower()


def test_graph_error_on_one_retriever_does_not_block_others():
    graph = FakeGraph(
        rows_by_substring={
            "TARGETS_BIOMARKER": [TRIAL_ROW],
        },
        fail_on_substring={"split(v.hgvs_p": OSError("graph down")},
    )
    result = retrieve(
        RetrievalQuery(genes=("ERBB2",), include_trials=True, k=5),
        graph=graph,
    )
    assert "entity_match" in result.skipped
    trials = [e for e in result.evidence if e.kind == "trial"]
    assert trials, "neighbour expansion should still return trials"


def test_relaxed_match_never_repeats_an_entity_match_source():
    """The same CIViC item from both retrievers would collect two fusion votes
    and outrank the exact match; relaxed results must exclude it."""
    graph = FakeGraph(
        rows_by_substring={
            "split(v.hgvs_p": [ENTITY_ROW],  # entity_match
            "NOT v.name IN $exclude_variants": [ENTITY_ROW],  # relaxed same-gene
        }
    )
    result = retrieve(RetrievalQuery(genes=("ERBB2",), include_trials=False, k=5), graph=graph)
    item = next(e for e in result.evidence if e.source_id == "civic:42")
    assert item.retrievers == ("entity_match",)
