"""Map graph rows to `Evidence` records with stable source ids."""

from __future__ import annotations

from secondlook.retrieval.types import Evidence


def _provenance_from_row(
    source: str | None,
    source_version: str | None,
    retrieved_at: str | None,
) -> dict[str, str | None]:
    return {
        "source": source,
        "source_version": source_version,
        "retrieved_at": retrieved_at,
    }


def civic_source_id(civic_id) -> str:
    return f"civic:{civic_id}"


def publication_source_id(pmid) -> str:
    return f"pmid:{pmid}"


def trial_source_id(registry_id: str) -> str:
    reg = (registry_id or "").strip()
    upper = reg.upper()
    if upper.startswith("NCT"):
        return f"nct:{upper}"
    return f"trial:{reg}"


def evidence_item_from_row(
    row: list,
    *,
    retriever: str,
    path: tuple[str, ...] = (),
    rank_score: float = 0.0,
) -> Evidence | None:
    """Build Evidence from entity/relaxed Cypher rows."""
    (
        gene,
        variant,
        drug,
        disease,
        level,
        summary,
        citation_url,
        civic_id,
        e_source,
        e_source_version,
        e_retrieved_at,
    ) = row
    if not citation_url:
        return None
    title_parts = [p for p in (gene, variant) if p]
    title = " ".join(title_parts) if title_parts else "Evidence Item"
    if drug:
        title += f" → {drug}"
    if disease:
        title += f" in {disease}"
    return Evidence(
        source_id=civic_source_id(civic_id),
        kind="evidence_item",
        title=title,
        text=summary or "",
        citation_url=citation_url,
        evidence_level=level,
        gene=gene,
        variant=variant,
        disease=disease,
        drug=drug,
        provenance=_provenance_from_row(e_source, e_source_version, e_retrieved_at),
        retrievers=(retriever,),
        scores={retriever: rank_score},
        score=rank_score,
        path=path,
    )


def publication_from_row(
    row: list,
    *,
    retriever: str,
    path: tuple[str, ...] = (),
    rank_score: float = 0.0,
) -> Evidence | None:
    pmid, title, abstract, pub_source, pub_source_version, pub_retrieved_at = row
    if not pmid:
        return None
    citation_url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    return Evidence(
        source_id=publication_source_id(pmid),
        kind="publication",
        title=title or f"PubMed {pmid}",
        text=abstract or title or "",
        citation_url=citation_url,
        evidence_level=None,
        gene=None,
        variant=None,
        disease=None,
        drug=None,
        provenance=_provenance_from_row(pub_source, pub_source_version, pub_retrieved_at),
        retrievers=(retriever,),
        scores={retriever: rank_score},
        score=rank_score,
        path=path,
    )


def trial_from_row(
    row: list,
    *,
    retriever: str,
    gene: str | None,
    disease: str | None,
    path: tuple[str, ...] = (),
    rank_score: float = 0.0,
) -> Evidence | None:
    (
        registry_id,
        brief_title,
        status,
        phase,
        eligibility_url,
        t_source,
        t_source_version,
        t_retrieved_at,
        last_update_posted,
    ) = row
    citation_url = eligibility_url
    if not citation_url and registry_id:
        citation_url = f"https://clinicaltrials.gov/study/{registry_id}"
    if not citation_url:
        return None
    provenance = _provenance_from_row(t_source, t_source_version, t_retrieved_at)
    if last_update_posted:
        provenance = {**provenance, "last_update_posted": last_update_posted}
    text = " | ".join(p for p in (status, phase, brief_title) if p)
    return Evidence(
        source_id=trial_source_id(registry_id),
        kind="trial",
        title=brief_title or registry_id,
        text=text,
        citation_url=citation_url,
        evidence_level=None,
        gene=gene,
        variant=None,
        disease=disease,
        drug=None,
        provenance=provenance,
        retrievers=(retriever,),
        scores={retriever: rank_score},
        score=rank_score,
        path=path,
    )


def merge_evidence(base: Evidence, other: Evidence) -> Evidence:
    """Keep the richer record when fusing duplicate `source_id`s."""
    retrievers = tuple(dict.fromkeys((*base.retrievers, *other.retrievers)))
    scores = {**base.scores, **other.scores}
    text = base.text if len(base.text) >= len(other.text) else other.text
    title = base.title if len(base.title) >= len(other.title) else other.title
    if len(base.provenance) >= len(other.provenance):
        provenance = base.provenance
    else:
        provenance = other.provenance
    return Evidence(
        source_id=base.source_id,
        kind=base.kind,
        title=title,
        text=text,
        citation_url=base.citation_url or other.citation_url,
        evidence_level=base.evidence_level if base.evidence_level else other.evidence_level,
        gene=base.gene or other.gene,
        variant=base.variant or other.variant,
        disease=base.disease or other.disease,
        drug=base.drug or other.drug,
        provenance=provenance,
        retrievers=retrievers,
        scores=scores,
        score=max(base.score, other.score),
        path=base.path if base.path else other.path,
    )
