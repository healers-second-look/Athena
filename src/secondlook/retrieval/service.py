"""GraphRAG retrieval orchestration."""

from __future__ import annotations

from secondlook.retrieval.expand import expand_query
from secondlook.retrieval.fusion import apply_prior, reciprocal_rank_fusion
from secondlook.retrieval.graph_port import GraphPort, connect_default_graph
from secondlook.retrieval.rerank import IdentityReranker, Reranker
from secondlook.retrieval.retrievers import (
    entity_match,
    neighbour_expansion,
    relaxed_match,
    semantic_match,
)
from secondlook.retrieval.types import Evidence, RetrievalQuery, RetrievalResult


def _redis_error_types() -> tuple[type[BaseException], ...]:
    types: list[type[BaseException]] = [OSError]
    try:
        import redis.exceptions as redis_exc
    except ImportError:
        return tuple(types)
    types.append(redis_exc.RedisError)
    return tuple(types)


_GRAPH_ERRORS = _redis_error_types()


def _run_retriever(name: str, fn, skipped: dict[str, str]) -> list[Evidence]:
    try:
        return fn()
    except _GRAPH_ERRORS as exc:
        skipped[name] = str(exc)
        return []


def _truncate(
    evidence: list[Evidence],
    *,
    k: int,
) -> list[Evidence]:
    trials = [e for e in evidence if e.kind == "trial"]
    other = [e for e in evidence if e.kind != "trial"]
    return other[:k] + trials[:k]


def retrieve(
    query: RetrievalQuery,
    *,
    graph: GraphPort | None = None,
    reranker: Reranker | None = None,
) -> RetrievalResult:
    """Expand the query, run retrievers, fuse with RRF+prior, and rerank."""
    handle = graph if graph is not None else connect_default_graph()
    rerank = reranker if reranker is not None else IdentityReranker()
    expanded, query_expansion = expand_query(query)
    skipped: dict[str, str] = {}

    entity = _run_retriever("entity_match", lambda: entity_match(handle, expanded), skipped)
    relaxed = _run_retriever(
        "relaxed_match",
        lambda: relaxed_match(handle, expanded, entity_count=len(entity)),
        skipped,
    )
    # Relaxation means "other evidence"; an item entity_match already found must
    # not collect a second fusion vote and outrank the exact match.
    found = {e.source_id for e in entity}
    relaxed = [e for e in relaxed if e.source_id not in found]

    civic_ids: list[int | str] = []
    for item in (*entity, *relaxed):
        if item.kind == "evidence_item" and item.source_id.startswith("civic:"):
            civic_ids.append(item.source_id.split(":", 1)[1])

    neighbour = _run_retriever(
        "neighbour_expansion",
        lambda: neighbour_expansion(handle, expanded, civic_ids=tuple(civic_ids)),
        skipped,
    )

    try:
        semantic, semantic_reason = semantic_match(handle, expanded)
    except _GRAPH_ERRORS as exc:
        semantic = []
        semantic_reason = str(exc)
    if semantic_reason:
        skipped["semantic"] = semantic_reason

    ranked_lists = {
        "entity_match": entity,
        "relaxed_match": relaxed,
        "neighbour_expansion": neighbour,
        "semantic": semantic,
    }
    fused = reciprocal_rank_fusion(ranked_lists)
    prioritized = apply_prior(fused)
    reranked = rerank.rerank(query, prioritized)
    final = _truncate(reranked, k=query.k)
    return RetrievalResult(
        evidence=final,
        skipped=skipped,
        query_expansion=query_expansion,
    )
