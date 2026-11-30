"""Optional reranking stage after fusion."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from secondlook.retrieval.types import Evidence, RetrievalQuery


@runtime_checkable
class Reranker(Protocol):
    def rerank(self, query: RetrievalQuery, evidence: list[Evidence]) -> list[Evidence]: ...


class IdentityReranker:
    """Pass-through reranker (default)."""

    def rerank(self, query: RetrievalQuery, evidence: list[Evidence]) -> list[Evidence]:
        return evidence
