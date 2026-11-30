"""Reciprocal rank fusion and deterministic evidence priors."""

from __future__ import annotations

from datetime import UTC, datetime

from secondlook.retrieval.evidence_build import merge_evidence
from secondlook.retrieval.types import Evidence

# Prior weights for CIViC evidence levels (higher is better).
_LEVEL_PRIOR: dict[str | None, float] = {
    "A": 1.40,
    "B": 1.28,
    "C": 1.16,
    "D": 1.08,
    "E": 1.04,
    None: 1.0,
}
_CITATION_BONUS = 1.03
_FULL_PROVENANCE_BONUS = 1.02
_RECENCY_BONUS = 1.02
_RECENCY_HALF_LIFE_DAYS = 365.0


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[Evidence]],
    *,
    k: int = 60,
) -> list[Evidence]:
    """Merge ranked retriever lists with RRF keyed on `source_id`."""
    fused: dict[str, Evidence] = {}
    total_scores: dict[str, float] = {}
    for retriever, ranked in ranked_lists.items():
        if not ranked:
            continue
        for rank, item in enumerate(ranked, start=1):
            rrf = 1.0 / (k + rank)
            total_scores[item.source_id] = total_scores.get(item.source_id, 0.0) + rrf
            scored = Evidence(
                source_id=item.source_id,
                kind=item.kind,
                title=item.title,
                text=item.text,
                citation_url=item.citation_url,
                evidence_level=item.evidence_level,
                gene=item.gene,
                variant=item.variant,
                disease=item.disease,
                drug=item.drug,
                provenance=item.provenance,
                retrievers=(retriever,),
                scores={retriever: rrf},
                score=rrf,
                path=item.path,
            )
            if item.source_id in fused:
                merged = merge_evidence(fused[item.source_id], scored)
                fused[item.source_id] = Evidence(
                    source_id=merged.source_id,
                    kind=merged.kind,
                    title=merged.title,
                    text=merged.text,
                    citation_url=merged.citation_url,
                    evidence_level=merged.evidence_level,
                    gene=merged.gene,
                    variant=merged.variant,
                    disease=merged.disease,
                    drug=merged.drug,
                    provenance=merged.provenance,
                    retrievers=merged.retrievers,
                    scores=merged.scores,
                    score=total_scores[item.source_id],
                    path=merged.path,
                )
            else:
                fused[item.source_id] = scored
    return sorted(
        (
            Evidence(
                source_id=item.source_id,
                kind=item.kind,
                title=item.title,
                text=item.text,
                citation_url=item.citation_url,
                evidence_level=item.evidence_level,
                gene=item.gene,
                variant=item.variant,
                disease=item.disease,
                drug=item.drug,
                provenance=item.provenance,
                retrievers=item.retrievers,
                scores=item.scores,
                score=total_scores[item.source_id],
                path=item.path,
            )
            for item in fused.values()
        ),
        key=lambda e: (-e.score, e.source_id),
    )


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _recency_factor(provenance: dict[str, str | None]) -> float:
    for key in ("retrieved_at", "last_update_posted"):
        parsed = _parse_iso(provenance.get(key))
        if parsed is None:
            continue
        age_days = (datetime.now(UTC) - parsed.astimezone(UTC)).total_seconds() / 86400.0
        if age_days < 0:
            return _RECENCY_BONUS
        decay = 0.5 ** (age_days / _RECENCY_HALF_LIFE_DAYS)
        return 1.0 + (_RECENCY_BONUS - 1.0) * decay
    return 1.0


def apply_prior(evidence: list[Evidence]) -> list[Evidence]:
    """Multiply RRF scores by a deterministic evidence prior.

      Level prior: A > B > C > D > E > missing (see ``_LEVEL_PRIOR``).
      Small bonuses when ``citation_url`` and full provenance are present, plus
    a recency factor from ``retrieved_at`` or trial ``last_update_posted``.
    """
    updated: list[Evidence] = []
    for item in evidence:
        factor = _LEVEL_PRIOR.get(item.evidence_level, 1.0)
        if item.citation_url:
            factor *= _CITATION_BONUS
        prov = item.provenance or {}
        if all(prov.get(k) for k in ("source", "source_version", "retrieved_at")):
            factor *= _FULL_PROVENANCE_BONUS
        factor *= _recency_factor(prov)
        updated.append(
            Evidence(
                source_id=item.source_id,
                kind=item.kind,
                title=item.title,
                text=item.text,
                citation_url=item.citation_url,
                evidence_level=item.evidence_level,
                gene=item.gene,
                variant=item.variant,
                disease=item.disease,
                drug=item.drug,
                provenance=item.provenance,
                retrievers=item.retrievers,
                scores=dict(item.scores),
                score=item.score * factor,
                path=item.path,
            )
        )
    return sorted(updated, key=lambda e: (-e.score, e.source_id))
