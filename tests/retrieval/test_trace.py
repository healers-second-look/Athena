"""Retrieval spans must not include query text."""

from __future__ import annotations

import dataclasses
import json

from secondlook.llm.trace import InMemorySink, start_trace
from secondlook.retrieval import RetrievalQuery, retrieve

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


def test_retrieve_records_parent_and_retriever_spans():
    query_text = "sensitive free-text query about EGFR"
    graph = FakeGraph(rows_by_substring={"EGFR": [ENTITY_ROW]})
    sink = InMemorySink()
    with start_trace("retrieval", sink=sink):
        retrieve(
            RetrievalQuery(genes=("ERBB2",), free_text=query_text, k=5),
            graph=graph,
        )
    blob = json.dumps(dataclasses.asdict(sink.traces[0]))
    assert query_text not in blob
    names = [s.name for s in sink.traces[0].spans]
    assert "retrieve" in names
    assert "entity_match" in names
    assert "relaxed_match" in names
    assert "neighbour_expansion" in names
    assert "semantic" in names
    parent = next(s for s in sink.traces[0].spans if s.name == "retrieve")
    child = next(s for s in sink.traces[0].spans if s.name == "entity_match")
    assert child.parent_id == parent.span_id
