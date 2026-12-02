"""Trial lookup matches the case's disease regardless of letter case (live FalkorDB)."""

from __future__ import annotations

import pytest

from secondlook.signals.trials import lookup_candidate_trials

pytestmark = pytest.mark.integration

GRAPH = "athena_test_trials_disease_case"


@pytest.fixture
def graph():
    pytest.importorskip("falkordb", reason="falkordb client not installed")
    redis_exceptions = pytest.importorskip("redis.exceptions")
    import os

    from falkordb import FalkorDB

    try:
        db = FalkorDB(
            host=os.environ.get("FALKORDB_HOST", "localhost"),
            port=int(os.environ.get("FALKORDB_PORT", "6379")),
        )
        g = db.select_graph(GRAPH)
        g.query("RETURN 1")
    except (redis_exceptions.ConnectionError, redis_exceptions.TimeoutError) as exc:
        pytest.skip(f"FalkorDB not reachable ({exc})")
    g.query(
        "CREATE (t:Trial {registry_id: 'NCT00000001', status: 'RECRUITING'})"
        "-[:TARGETS_BIOMARKER]->(:Gene {symbol: 'PIK3CA'}), "
        "(t)-[:RECRUITS_FOR]->(:Disease {name: 'Breast Cancer'})"
    )
    yield g
    g.delete()


def test_lower_case_case_disease_finds_title_case_graph_disease(graph):
    rows = lookup_candidate_trials("PIK3CA", disease="breast cancer", graph=graph)
    assert [r[0] for r in rows] == ["NCT00000001"]
