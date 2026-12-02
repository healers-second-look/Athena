"""Happy-path agent tool calls against fakes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from query.fakes import FakeCase, FakeEvent, FakeStore
from retrieval.fake_graph import FakeGraph as RetrievalFakeGraph
from tier1.test_access_pathway_query import IN_PATHWAY, OSIMERTINIB, RoutingGraph

from secondlook.agent.tools import ToolContext, default_tools, execute, tool_by_name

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


def test_evidence_search_returns_matching_source_ids():
    graph = RetrievalFakeGraph(rows_by_substring={"split(v.hgvs_p": [ENTITY_ROW]})
    tool = tool_by_name("evidence_search")
    result = execute(tool, {"genes": ["ERBB2"], "k": 5}, ToolContext(graph=graph))
    assert result.error is None
    ids = [row["source_id"] for row in result.content["items"]]
    assert ids
    assert result.source_ids == tuple(ids)


def test_trial_search_returns_nct_ids():
    graph = RetrievalFakeGraph(rows_by_substring={"TARGETS_BIOMARKER": [TRIAL_ROW]})
    tool = tool_by_name("trial_search")
    result = execute(
        tool,
        {"genes": ["ERBB2"], "disease": "Breast Cancer", "k": 5},
        ToolContext(graph=graph),
    )
    assert result.error is None
    trial = next(row for row in result.content["items"] if row["source_id"].startswith("nct:"))
    assert trial["status"] == "RECRUITING"
    assert trial["phase"] == "Phase 2"
    assert result.source_ids == tuple(row["source_id"] for row in result.content["items"])


def test_literature_search_reports_semantic_unavailable():
    graph = RetrievalFakeGraph(rows_by_substring={"split(v.hgvs_p": []})
    tool = tool_by_name("literature_search")
    result = execute(tool, {"query": "EGFR inhibitor resistance"}, ToolContext(graph=graph))
    assert result.error is None
    assert result.content["unavailable_reason"]
    assert result.content["items"] == []
    assert result.source_ids == ()


def test_access_pathways_returns_pathway_source_ids():
    graph = RoutingGraph(drugs=[OSIMERTINIB], pathways=[IN_PATHWAY])
    tool = tool_by_name("access_pathways")
    result = execute(tool, {"drug": "osimertinib", "country": "india"}, ToolContext(graph=graph))
    assert result.error is None
    row = result.content["items"][0]
    assert row["source_id"] == f"pathway:{row['pathway_id']}"
    assert result.source_ids == (row["source_id"],)


def test_case_timeline_events_and_derived_state():
    case_id = uuid.uuid4()
    store = FakeStore(
        case=FakeCase(id=case_id, label="C", cancer_type="NSCLC"),
        events=[
            FakeEvent(
                id=uuid.uuid4(),
                event_type="ALTERATION_OBSERVED",
                payload={"gene": "EGFR", "variant": "T790M"},
                occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
                recorded_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        ],
    )
    tool = tool_by_name("case_timeline")
    result = execute(tool, {"case_id": str(case_id)}, ToolContext(case_store=store))
    assert result.error is None
    assert result.content["derived_state"]["alterations"][0]["gene"] == "EGFR"
    event_ids = [row["source_id"] for row in result.content["events"]]
    assert result.source_ids == tuple(event_ids)


def test_trial_match_returns_nct_source_ids(monkeypatch):
    case_id = uuid.uuid4()
    store = FakeStore(
        case=FakeCase(id=case_id, label="C", cancer_type="NSCLC"),
        events=[
            FakeEvent(
                id=uuid.uuid4(),
                event_type="ALTERATION_OBSERVED",
                payload={"gene": "EGFR", "variant": "T790M"},
                occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
                recorded_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        ],
    )
    from secondlook.query.contracts import TrialMatchResult
    from secondlook.query.result import QueryResult

    def fake_match_trials_for_case(store, cid, *, graph=None, extractor=None, match_fn=None):
        del store, cid, graph, extractor, match_fn
        return QueryResult(
            items=(
                TrialMatchResult(
                    trial_id="NCT01234567",
                    bucket="eligible",
                    matched_criteria=["Age >= 18"],
                ),
            )
        )

    import secondlook.agent.tools.trial_match as trial_match_mod

    monkeypatch.setattr(trial_match_mod, "match_trials_for_case", fake_match_trials_for_case)

    tool = tool_by_name("trial_match")
    result = execute(tool, {"case_id": str(case_id)}, ToolContext(case_store=store))
    assert result.error is None
    assert result.content["items"][0]["source_id"] == "nct:NCT01234567"
    assert result.source_ids == ("nct:NCT01234567",)


def test_specs_cover_all_default_tools():
    from secondlook.agent.tools import specs

    tool_specs = specs()
    assert len(tool_specs) == len(default_tools())
    for spec in tool_specs:
        assert spec.name and spec.description and spec.parameters.get("type") == "object"
