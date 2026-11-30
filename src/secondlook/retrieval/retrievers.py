"""Deterministic graph retrievers over the FalkorDB evidence graph."""

from __future__ import annotations

from secondlook.retrieval.evidence_build import (
    evidence_item_from_row,
    merge_evidence,
    publication_from_row,
    trial_from_row,
)
from secondlook.retrieval.graph_port import GraphPort
from secondlook.retrieval.types import Evidence, ExpandedQuery
from secondlook.tier1.graph_schema import (
    CITES,
    HAS_VARIANT,
    INVESTIGATES,
    PREDICTS_RESPONSE_TO,
    RECRUITS_FOR,
    SUPPORTS,
    TARGETS_BIOMARKER,
)

_ENTITY_MATCH = f"""
MATCH (g:Gene)-[:{HAS_VARIANT}]->(v:Variant)
WHERE (size($genes) > 0 AND g.symbol IN $genes)
   OR (size($genes) = 0 AND (
        v.name IN $variants
        OR v.hgvs_p IN $variants
        OR (v.hgvs_p IS NOT NULL AND split(v.hgvs_p, ':')[1] IN $variants)))
MATCH (e:EvidenceItem)-[:{SUPPORTS}]->(v)
WHERE e.citation_url IS NOT NULL
OPTIONAL MATCH (v)-[:{PREDICTS_RESPONSE_TO}]->(d:Drug)
OPTIONAL MATCH (v)-[:OBSERVED_IN]->(dis:Disease)
RETURN g.symbol AS gene, coalesce(v.hgvs_p, v.name) AS variant, d.name AS drug,
       dis.name AS disease, e.evidence_level AS level, e.summary AS summary,
       e.citation_url AS citation_url, e.civic_id AS civic_id,
       e.source AS e_source, e.source_version AS e_source_version,
       e.retrieved_at AS e_retrieved_at
ORDER BY CASE WHEN e.evidence_level IS NULL THEN 1 ELSE 0 END, e.evidence_level ASC
LIMIT $limit
"""

_RELAXED_SAME_GENE = f"""
MATCH (g:Gene {{symbol: $gene}})-[:{HAS_VARIANT}]->(v:Variant)
WHERE (v.name IS NULL OR NOT v.name IN $exclude_variants)
  AND (v.hgvs_p IS NULL OR NOT v.hgvs_p IN $exclude_variants)
  AND (v.hgvs_p IS NULL OR NOT split(v.hgvs_p, ':')[1] IN $exclude_variants)
MATCH (e:EvidenceItem)-[:{SUPPORTS}]->(v)
WHERE e.citation_url IS NOT NULL AND e.evidence_level IN ['A','B','C','D','E']
OPTIONAL MATCH (v)-[:{PREDICTS_RESPONSE_TO}]->(d:Drug)
OPTIONAL MATCH (v)-[:OBSERVED_IN]->(dis:Disease)
RETURN g.symbol AS gene, coalesce(v.hgvs_p, v.name) AS variant, d.name AS drug,
       dis.name AS disease, e.evidence_level AS level, e.summary AS summary,
       e.citation_url AS citation_url, e.civic_id AS civic_id,
       e.source AS e_source, e.source_version AS e_source_version,
       e.retrieved_at AS e_retrieved_at
ORDER BY e.evidence_level ASC
LIMIT $limit
"""

_RELAXED_DISEASE_DRUG_CLASS = f"""
MATCH (dis:Disease)<-[:OBSERVED_IN]-(v:Variant)
WHERE toLower(dis.name) = $disease
MATCH (v)-[:{PREDICTS_RESPONSE_TO}]->(d:Drug)
MATCH (e:EvidenceItem)-[:{SUPPORTS}]->(v)
WHERE e.citation_url IS NOT NULL AND e.evidence_level IN ['A','B','C','D','E']
  AND d.drug_class = $drug_class
OPTIONAL MATCH (g:Gene)-[:{HAS_VARIANT}]->(v)
RETURN g.symbol AS gene, coalesce(v.hgvs_p, v.name) AS variant, d.name AS drug,
       dis.name AS disease, e.evidence_level AS level, e.summary AS summary,
       e.citation_url AS citation_url, e.civic_id AS civic_id,
       e.source AS e_source, e.source_version AS e_source_version,
       e.retrieved_at AS e_retrieved_at
ORDER BY e.evidence_level ASC
LIMIT $limit
"""

_TRIALS_BY_GENE = f"""
MATCH (t:Trial)-[:{TARGETS_BIOMARKER}]->(g:Gene)
WHERE g.symbol IN $genes
OPTIONAL MATCH (t)-[:{RECRUITS_FOR}]->(d:Disease)
RETURN t.registry_id, t.brief_title, t.status, t.phase, t.eligibility_url,
       t.source, t.source_version, t.retrieved_at, t.last_update_posted,
       g.symbol AS gene, d.name AS disease,
        CASE WHEN $disease IS NOT NULL AND toLower(d.name) = $disease
             THEN 0 ELSE 1 END AS disease_rank
ORDER BY disease_rank ASC, t.registry_id ASC
LIMIT $limit
"""

_PUBLICATIONS_BY_CIVIC = f"""
MATCH (e:EvidenceItem)-[:{SUPPORTS}]->(v:Variant)<-[:{HAS_VARIANT}]-(g:Gene)
WHERE e.civic_id IN $civic_ids
MATCH (e)-[:{CITES}]->(p:Publication)
RETURN p.pmid, p.title, p.abstract, p.source, p.source_version, p.retrieved_at
ORDER BY p.pmid ASC
LIMIT $limit
"""

_TRIALS_BY_DRUG = f"""
MATCH (t:Trial)-[:{INVESTIGATES}]->(d:Drug)
WHERE d.name IN $drugs
RETURN t.registry_id, t.brief_title, t.status, t.phase, t.eligibility_url,
       t.source, t.source_version, t.retrieved_at, t.last_update_posted,
       NULL AS gene, NULL AS disease, 0 AS disease_rank
ORDER BY t.registry_id ASC
LIMIT $limit
"""

_DRUG_CLASS_LOOKUP = """
MATCH (d:Drug {name: $drug})
RETURN d.drug_class LIMIT 1
"""


def dedupe_ranked(items: list[Evidence]) -> list[Evidence]:
    """One entry per source_id, at its best (first) rank.

    The Cypher returns one row per evidence x drug x disease (and a trial once
    per linked gene/disease), so the same source can appear several times in
    one ranked list. Left in, reciprocal rank fusion would count it once per
    duplicate and the duplicates would crowd unique sources out of the top k.
    Later duplicates are merged into the first, so no field is lost.
    """
    by_id: dict[str, Evidence] = {}
    for item in items:
        by_id[item.source_id] = (
            merge_evidence(by_id[item.source_id], item) if item.source_id in by_id else item
        )
    return list(by_id.values())


def entity_match_cypher() -> str:
    """Public accessor for tests asserting variant-matching rules."""
    return _ENTITY_MATCH


def _rank_entity_rows(rows: list[list], expanded: ExpandedQuery) -> list[list]:
    disease = expanded.disease
    drugs = set(expanded.drugs)
    variants = set(expanded.variants)

    def boost(index: int) -> tuple[int, int, int]:
        row = rows[index]
        _gene, row_variant, drug, row_disease, level, *_rest = row
        match = 0
        # A gene query returns every variant of the gene; the one the user
        # named must come first ("NP_006209.2:p.Glu542Lys" matches "p.Glu542Lys").
        if variants and row_variant:
            protein_part = str(row_variant).split(":", 1)[-1]
            if row_variant in variants or protein_part in variants:
                match += 4
        if disease and row_disease and disease in row_disease.lower():
            match += 2
        if drugs and drug is not None and drug in drugs:
            match += 1
        level_rank = 0 if level else 1
        return (-match, level_rank, index)

    order = sorted(range(len(rows)), key=boost)
    return [rows[i] for i in order]


def entity_match(graph: GraphPort, expanded: ExpandedQuery) -> list[Evidence]:
    if not expanded.genes and not expanded.variants:
        return []
    limit = max(expanded.k * 3, expanded.k)
    result = graph.query(
        _ENTITY_MATCH,
        params={
            "genes": list(expanded.genes),
            "variants": list(expanded.variants),
            "limit": limit,
        },
    )
    rows = _rank_entity_rows(list(result.result_set or []), expanded)
    out: list[Evidence] = []
    for rank, row in enumerate(rows, start=1):
        item = evidence_item_from_row(
            row,
            retriever="entity_match",
            path=("Gene", "Variant", "EvidenceItem"),
            rank_score=1.0 / rank,
        )
        if item is not None:
            out.append(item)
    return dedupe_ranked(out)[: expanded.k]


def relaxed_match(
    graph: GraphPort,
    expanded: ExpandedQuery,
    *,
    entity_count: int,
) -> list[Evidence]:
    if entity_count >= expanded.k:
        return []
    need = expanded.k - entity_count
    out: list[Evidence] = []
    for gene in expanded.genes:
        result = graph.query(
            _RELAXED_SAME_GENE,
            params={
                "gene": gene,
                "exclude_variants": list(expanded.variants),
                "limit": need,
            },
        )
        for rank, row in enumerate(result.result_set or [], start=1):
            item = evidence_item_from_row(
                row,
                retriever="relaxed_match",
                path=("Gene", "Variant", "EvidenceItem", "relaxed"),
                rank_score=1.0 / rank,
            )
            if item is not None:
                out.append(item)
        if out:
            return dedupe_ranked(out)[:need]

    drug_class: str | None = None
    for drug in expanded.drugs:
        lookup = graph.query(_DRUG_CLASS_LOOKUP, params={"drug": drug})
        rows = lookup.result_set or []
        if rows and rows[0][0]:
            drug_class = rows[0][0]
            break
    if expanded.disease and drug_class:
        result = graph.query(
            _RELAXED_DISEASE_DRUG_CLASS,
            params={
                "disease": expanded.disease,
                "drug_class": drug_class,
                "limit": need,
            },
        )
        for rank, row in enumerate(result.result_set or [], start=1):
            item = evidence_item_from_row(
                row,
                retriever="relaxed_match",
                path=("Disease", "Variant", "EvidenceItem", "relaxed"),
                rank_score=1.0 / rank,
            )
            if item is not None:
                out.append(item)
    return dedupe_ranked(out)[:need]


def neighbour_expansion(
    graph: GraphPort,
    expanded: ExpandedQuery,
    *,
    civic_ids: tuple[int | str, ...],
) -> list[Evidence]:
    out: list[Evidence] = []
    limit = expanded.k

    if expanded.include_trials and expanded.genes:
        result = graph.query(
            _TRIALS_BY_GENE,
            params={
                "genes": list(expanded.genes),
                "disease": expanded.disease,
                "limit": limit,
            },
        )
        for rank, row in enumerate(result.result_set or [], start=1):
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
                gene,
                disease,
                _disease_rank,
            ) = row
            trial_row = [
                registry_id,
                brief_title,
                status,
                phase,
                eligibility_url,
                t_source,
                t_source_version,
                t_retrieved_at,
                last_update_posted,
            ]
            item = trial_from_row(
                trial_row,
                retriever="neighbour_expansion",
                gene=gene,
                disease=disease,
                path=("Trial", TARGETS_BIOMARKER, "Gene"),
                rank_score=1.0 / rank,
            )
            if item is not None:
                out.append(item)

    if civic_ids:
        result = graph.query(
            _PUBLICATIONS_BY_CIVIC,
            params={"civic_ids": list(civic_ids), "limit": limit},
        )
        for rank, row in enumerate(result.result_set or [], start=1):
            item = publication_from_row(
                row,
                retriever="neighbour_expansion",
                path=("EvidenceItem", CITES, "Publication"),
                rank_score=1.0 / rank,
            )
            if item is not None:
                out.append(item)

    if expanded.include_trials and expanded.drugs:
        result = graph.query(
            _TRIALS_BY_DRUG,
            params={"drugs": list(expanded.drugs), "limit": limit},
        )
        for rank, row in enumerate(result.result_set or [], start=1):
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
                _gene,
                _disease,
                _disease_rank,
            ) = row
            trial_row = [
                registry_id,
                brief_title,
                status,
                phase,
                eligibility_url,
                t_source,
                t_source_version,
                t_retrieved_at,
                last_update_posted,
            ]
            item = trial_from_row(
                trial_row,
                retriever="neighbour_expansion",
                gene=None,
                disease=None,
                path=("Trial", INVESTIGATES, "Drug"),
                rank_score=1.0 / rank,
            )
            if item is not None:
                out.append(item)

    return dedupe_ranked(out)


def semantic_match(graph: GraphPort, expanded: ExpandedQuery) -> tuple[list[Evidence], str | None]:
    if not expanded.free_text:
        return [], None
    try:
        from secondlook.tier1.semantic_retrieval import retrieve_semantic
    except ImportError:
        return [], "sentence-transformers not installed"
    graph_errors: tuple[type[BaseException], ...] = (OSError,)
    try:
        import redis.exceptions as redis_exc

        graph_errors = (OSError, redis_exc.RedisError)
    except ImportError:
        pass
    try:
        result = retrieve_semantic(expanded.free_text, top_k=expanded.k, graph=graph)
    except ModuleNotFoundError:
        return [], "sentence-transformers not installed"
    except ImportError:
        return [], "sentence-transformers not installed"
    except graph_errors as exc:
        return [], f"semantic retrieval failed: {exc}"

    out: list[Evidence] = []
    for rank, item in enumerate(result.items, start=1):
        citation = item.get("citation") or {}
        url = citation.get("url")
        if not url:
            continue
        civic_id = citation.get("id")
        source_id = f"civic:{civic_id}" if civic_id else f"semantic:{rank}"
        level = item.get("evidence_level")
        if level == "literature":
            pmid = citation.get("id")
            if pmid:
                source_id = f"pmid:{pmid}"
        out.append(
            Evidence(
                source_id=source_id,
                kind="evidence_item" if civic_id else "publication",
                title=item.get("summary") or "Semantic match",
                text=item.get("summary") or "",
                citation_url=url,
                evidence_level=level if level in {"A", "B", "C", "D", "E"} else None,
                gene=None,
                variant=None,
                disease=None,
                drug=item.get("drug"),
                provenance={},
                retrievers=("semantic",),
                scores={"semantic": 1.0 / rank},
                score=1.0 / rank,
                path=("semantic",),
            )
        )
    return out, None
