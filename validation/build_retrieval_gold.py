#!/usr/bin/env python
"""Build a retrieval eval gold set from a live FalkorDB graph (read-only).

Does not import secondlook.retrieval or secondlook.chat.knowledge; Cypher here
is the source of truth for expected source ids.

Usage::

    python validation/build_retrieval_gold.py --graph harness_check \\
        --out tests/harness/eval_sets/retrieval_gold.yaml
"""

from __future__ import annotations

import argparse
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import yaml

BUILDER_VERSION = "1.0"

_VARIANT_SAMPLE_LIMIT = 30
_TRIAL_GENE_LIMIT = 5
_HER2_EXPECTED_CAP = 10
_DEFAULT_K = 10

_AA_3_TO_1: dict[str, str] = {
    "ALA": "A",
    "ARG": "R",
    "ASN": "N",
    "ASP": "D",
    "CYS": "C",
    "GLN": "Q",
    "GLU": "E",
    "GLY": "G",
    "HIS": "H",
    "ILE": "I",
    "LEU": "L",
    "LYS": "K",
    "MET": "M",
    "PHE": "F",
    "PRO": "P",
    "SER": "S",
    "THR": "T",
    "TRP": "W",
    "TYR": "Y",
    "VAL": "V",
    "TER": "*",
}

_LONG_PROTEIN = re.compile(
    r"^p\.([A-Za-z]{3})(\d{1,4})([A-Za-z]{3}|Ter|\*)$",
    re.IGNORECASE,
)

_VARIANTS_WITH_CITED_EVIDENCE = """
MATCH (g:Gene)-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE e.citation_url IS NOT NULL
WITH g, v, collect(DISTINCT e.civic_id) AS civic_ids
RETURN g.symbol AS gene, v.name AS variant_name, v.hgvs_p AS hgvs_p, civic_ids
ORDER BY g.symbol ASC, variant_name ASC
LIMIT $limit
"""

_EXPECTED_FOR_VARIANT = """
MATCH (g:Gene {symbol: $gene})-[:HAS_VARIANT]->(v:Variant)
WHERE v.name = $variant_name
   OR ($hgvs_p IS NOT NULL AND v.hgvs_p = $hgvs_p)
MATCH (e:EvidenceItem)-[:SUPPORTS]->(v)
WHERE e.citation_url IS NOT NULL
RETURN collect(DISTINCT e.civic_id) AS civic_ids
"""

_ERBB2_EVIDENCE = """
MATCH (g:Gene {symbol: 'ERBB2'})-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE e.citation_url IS NOT NULL
RETURN e.civic_id AS civic_id, e.evidence_level AS level
ORDER BY CASE WHEN e.evidence_level IS NULL THEN 1 ELSE 0 END,
         e.evidence_level ASC, e.civic_id ASC
"""

_TRIAL_GENES = """
MATCH (t:Trial)-[:TARGETS_BIOMARKER]->(g:Gene)
RETURN DISTINCT g.symbol AS symbol
ORDER BY symbol ASC
LIMIT $limit
"""

_TRIALS_FOR_GENE = """
MATCH (t:Trial)-[:TARGETS_BIOMARKER]->(g:Gene {symbol: $symbol})
RETURN collect(DISTINCT t.registry_id) AS registry_ids
"""


def connect_graph(graph_name: str):
    from falkordb import FalkorDB

    db = FalkorDB(
        host=os.environ.get("FALKORDB_HOST", "localhost"),
        port=int(os.environ.get("FALKORDB_PORT", "6379")),
    )
    return db.select_graph(graph_name)


def _rows(graph, query: str, params: dict | None = None) -> list[list]:
    result = graph.query(query, params) if params else graph.query(query)
    return list(result.result_set or [])


def _civic_ids(raw_ids: list) -> list[str]:
    return [f"civic:{cid}" for cid in sorted({int(x) for x in raw_ids if x is not None})]


def _protein_part(hgvs_p: str | None) -> str | None:
    if not hgvs_p:
        return None
    return hgvs_p.split(":", 1)[-1] if ":" in hgvs_p else hgvs_p


def _short_protein_form(protein: str) -> str | None:
    match = _LONG_PROTEIN.match(protein.strip())
    if not match:
        return None
    ref3, pos, alt3 = match.group(1), match.group(2), match.group(3)
    ref1 = _AA_3_TO_1.get(ref3.upper())
    if alt3.upper() in {"TER", "*"}:
        alt1 = "*"
    else:
        alt1 = _AA_3_TO_1.get(alt3.upper())
    if ref1 is None or alt1 is None:
        return None
    return f"{ref1}{pos}{alt1}"


def _trial_source_ids(registry_ids: list) -> list[str]:
    out: list[str] = []
    for reg in sorted({str(r) for r in registry_ids if r}):
        upper = reg.strip().upper()
        if upper.startswith("NCT"):
            out.append(f"nct:{upper}")
        else:
            out.append(f"trial:{reg}")
    return out


def _case(
    case_id: str,
    *,
    genes: list[str],
    variants: list[str],
    disease: str | None,
    include_trials: bool,
    expected: list[str],
    rationale: str,
    k: int = _DEFAULT_K,
) -> dict:
    return {
        "id": case_id,
        "query": {
            "genes": genes,
            "variants": variants,
            "disease": disease,
            "include_trials": include_trials,
            "k": k,
        },
        "expected_source_ids": expected,
        "rationale": rationale,
    }


def build_cases(graph) -> list[dict]:
    cases: list[dict] = []
    variant_rows = _rows(graph, _VARIANTS_WITH_CITED_EVIDENCE, {"limit": _VARIANT_SAMPLE_LIMIT})

    for gene, variant_name, hgvs_p, civic_ids in variant_rows:
        expected = _civic_ids(civic_ids)
        if not expected:
            continue
        slug_base = f"{gene}-{variant_name}".lower().replace(" ", "-").replace("/", "-")
        cases.append(
            _case(
                f"{slug_base}-canonical",
                genes=[gene],
                variants=[variant_name],
                disease=None,
                include_trials=False,
                expected=expected,
                rationale=f"all cited evidence supporting {gene} {variant_name}",
            )
        )
        protein = _protein_part(hgvs_p)
        if protein:
            short = _short_protein_form(protein)
            if short:
                cases.append(
                    _case(
                        f"{slug_base}-short-protein",
                        genes=[],
                        variants=[short],
                        disease=None,
                        include_trials=False,
                        expected=expected,
                        rationale=f"short protein form for {gene} {variant_name} ({short})",
                    )
                )
            cases.append(
                _case(
                    f"{slug_base}-long-protein",
                    genes=[],
                    variants=[protein],
                    disease=None,
                    include_trials=False,
                    expected=expected,
                    rationale=f"long protein form for {gene} {variant_name} ({protein})",
                )
            )

    her2_rows = _rows(graph, _ERBB2_EVIDENCE)
    her2_ids = _civic_ids([row[0] for row in her2_rows[:_HER2_EXPECTED_CAP]])
    if her2_ids:
        cases.append(
            _case(
                "her2-alias-erbb2",
                genes=["HER2"],
                variants=[],
                disease=None,
                include_trials=False,
                expected=her2_ids,
                rationale="HER2 gene alias expands to ERBB2 cited evidence (capped)",
            )
        )

    trial_genes = [row[0] for row in _rows(graph, _TRIAL_GENES, {"limit": _TRIAL_GENE_LIMIT})]
    for symbol in trial_genes:
        reg_rows = _rows(graph, _TRIALS_FOR_GENE, {"symbol": symbol})
        if not reg_rows:
            continue
        trial_expected = _trial_source_ids(reg_rows[0][0] or [])
        if not trial_expected:
            continue
        cases.append(
            _case(
                f"{symbol.lower()}-breast-trials",
                genes=[symbol],
                variants=[],
                disease="Breast Cancer",
                include_trials=True,
                expected=trial_expected,
                rationale=f"trials targeting biomarker {symbol} (Breast Cancer context)",
            )
        )

    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True, help="FalkorDB graph name")
    parser.add_argument("--out", required=True, type=Path, help="Output YAML path")
    args = parser.parse_args(argv)

    graph = connect_graph(args.graph)
    cases = build_cases(graph)
    variant_canonical = sum(1 for c in cases if c["id"].endswith("-canonical"))
    trial_cases = sum(1 for c in cases if c["id"].endswith("-breast-trials"))
    payload = {
        "graph": args.graph,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "builder_version": BUILDER_VERSION,
        "counts": {
            "total_cases": len(cases),
            "variant_canonical_cases": variant_canonical,
            "trial_cases": trial_cases,
        },
        "cases": cases,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(yaml.safe_dump(payload, sort_keys=False, default_flow_style=False))
    print(f"Wrote {len(cases)} case(s) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
