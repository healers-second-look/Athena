"""Query expansion: normalization, variant forms, and case-state hints."""

from __future__ import annotations

from secondlook.case.state import CaseState
from secondlook.retrieval.types import ExpandedQuery, RetrievalQuery
from secondlook.tier1.normalize import normalize_disease, normalize_gene, protein_variant_forms


def case_query_hints(
    case_state: CaseState,
    *,
    disease: str | None = None,
) -> dict[str, list[str]]:
    """Pure helper: genes, variants, drugs, and optional disease from a case."""
    genes: list[str] = []
    variants: list[str] = []
    drugs: list[str] = []
    seen_genes: set[str] = set()
    seen_variants: set[str] = set()
    seen_drugs: set[str] = set()

    for alt in case_state.alterations:
        for candidate in (alt.gene, normalize_gene(alt.gene)):
            if candidate and candidate not in seen_genes:
                seen_genes.add(candidate)
                genes.append(candidate)
        for form in protein_variant_forms(alt.variant):
            if form and form not in seen_variants:
                seen_variants.add(form)
                variants.append(form)

    for treatment in case_state.treatments:
        regimen = treatment.regimen.strip()
        if regimen and regimen not in seen_drugs:
            seen_drugs.add(regimen)
            drugs.append(regimen)

    hint: dict[str, list[str]] = {
        "genes_from_case": genes,
        "variants_from_case": variants,
        "drugs_from_case": drugs,
    }
    if disease:
        hint["disease_from_case"] = [disease]
    return hint


def expand_query(query: RetrievalQuery) -> tuple[ExpandedQuery, dict]:
    """Normalize and union case hints; return expanded query and expansion log."""
    expansion: dict[str, list[str] | str | None] = {
        "genes_added": [],
        "variants_added": [],
        "drugs_added": [],
        "gene_aliases": [],
        "variant_forms": [],
    }

    gene_set: list[str] = []
    seen_genes: set[str] = set()
    for symbol in query.genes:
        for candidate in (symbol, normalize_gene(symbol)):
            if candidate not in seen_genes:
                seen_genes.add(candidate)
                gene_set.append(candidate)
                if candidate != symbol:
                    expansion["gene_aliases"].append(f"{symbol}->{candidate}")  # type: ignore[union-attr]

    variant_set: list[str] = []
    seen_variants: set[str] = set()
    for token in query.variants:
        for form in protein_variant_forms(token):
            if form not in seen_variants:
                seen_variants.add(form)
                variant_set.append(form)
                if form != token:
                    expansion["variant_forms"].append(form)  # type: ignore[union-attr]

    drug_set = list(query.drugs)
    seen_drugs = set(drug_set)
    disease = query.disease

    if query.case_state is not None:
        hints = case_query_hints(query.case_state, disease=disease)
        expansion.update(hints)
        for gene in hints.get("genes_from_case", []):
            if gene not in seen_genes:
                seen_genes.add(gene)
                gene_set.append(gene)
                expansion["genes_added"].append(gene)  # type: ignore[union-attr]
        for variant in hints.get("variants_from_case", []):
            if variant not in seen_variants:
                seen_variants.add(variant)
                variant_set.append(variant)
                expansion["variants_added"].append(variant)  # type: ignore[union-attr]
        for drug in hints.get("drugs_from_case", []):
            if drug not in seen_drugs:
                seen_drugs.add(drug)
                drug_set.append(drug)
                expansion["drugs_added"].append(drug)  # type: ignore[union-attr]

    disease_norm = normalize_disease(disease) if disease else None

    expanded = ExpandedQuery(
        genes=tuple(gene_set),
        variants=tuple(variant_set),
        disease=disease_norm,
        drugs=tuple(drug_set),
        free_text=query.free_text,
        k=query.k,
        include_trials=query.include_trials,
    )
    return expanded, expansion
