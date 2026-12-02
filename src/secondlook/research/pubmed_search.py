"""Live PubMed search for general questions. Read-only: nothing is written to any graph."""

from __future__ import annotations

from secondlook.tier1.pubmed_loader import PubmedApiError, fetch_pubmed_abstracts


class PubmedUnavailable(RuntimeError):
    """PubMed could not be reached or answered unexpectedly."""


def search_pubmed(query: str, max_results: int) -> list[dict]:
    """Papers that have an abstract, most relevant first."""
    try:
        papers = fetch_pubmed_abstracts(f"({query}) AND hasabstract", max_results)
    except PubmedApiError as exc:
        raise PubmedUnavailable(str(exc)) from exc
    return [p for p in papers if p.get("abstract")]
