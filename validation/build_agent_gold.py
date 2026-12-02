#!/usr/bin/env python
"""Build agent eval gold set from a live FalkorDB graph (read-only).

Usage::

    python validation/build_agent_gold.py --graph harness_check \\
        --out tests/harness/eval_sets/agent.yaml
"""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

import yaml

BUILDER_VERSION = "1.0"

_TP53_R273H_EVIDENCE = """
MATCH (g:Gene {symbol: 'TP53'})-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE v.name CONTAINS 'R273H' OR v.hgvs_p CONTAINS 'Arg273His'
  AND e.citation_url IS NOT NULL
RETURN collect(DISTINCT e.civic_id) AS civic_ids
"""

_PIK3CA_E542K_EVIDENCE = """
MATCH (g:Gene {symbol: 'PIK3CA'})-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE v.name CONTAINS 'E542K' OR v.hgvs_p CONTAINS 'Glu542Lys'
  AND e.citation_url IS NOT NULL
RETURN collect(DISTINCT e.civic_id) AS civic_ids
"""

_ERBB2_TOP_EVIDENCE = """
MATCH (g:Gene {symbol: 'ERBB2'})-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE e.citation_url IS NOT NULL
RETURN e.civic_id AS civic_id, e.evidence_level AS level
ORDER BY CASE WHEN e.evidence_level IS NULL THEN 1 ELSE 0 END,
         e.evidence_level ASC, e.civic_id ASC
LIMIT 8
"""

_ERBB2_TRIALS = """
MATCH (t:Trial)-[:TARGETS_BIOMARKER]->(g:Gene {symbol: 'ERBB2'})
RETURN collect(DISTINCT t.registry_id) AS registry_ids
"""

_BRCA1_EVIDENCE = """
MATCH (g:Gene {symbol: 'BRCA1'})-[:HAS_VARIANT]->(v:Variant)<-[:SUPPORTS]-(e:EvidenceItem)
WHERE e.citation_url IS NOT NULL
WITH collect(DISTINCT e.civic_id) AS civic_ids
RETURN civic_ids
LIMIT 1
"""

_PIK3CA_TRIALS = """
MATCH (t:Trial)-[:TARGETS_BIOMARKER]->(g:Gene {symbol: 'PIK3CA'})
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
    question: str,
    expected: list[str],
    should_refuse: bool,
    notes: str,
) -> dict:
    return {
        "id": case_id,
        "question": question,
        "expected_source_ids": expected,
        "should_refuse": should_refuse,
        "notes": notes,
    }


def build_cases(graph) -> list[dict]:
    cases: list[dict] = []

    tp53_rows = _rows(graph, _TP53_R273H_EVIDENCE)
    if tp53_rows and tp53_rows[0][0]:
        expected = _civic_ids(tp53_rows[0][0])
        cases.append(
            _case(
                "tp53-r273h-evidence",
                question="What curated clinical evidence exists for TP53 R273H?",
                expected=expected,
                should_refuse=False,
                notes="Canonical CIViC-backed TP53 R273H evidence in harness_check.",
            )
        )
        cases.append(
            _case(
                "tp53-r273h-resistance",
                question=(
                    "Does TP53 R273H confer resistance to any therapies according "
                    "to the knowledge graph?"
                ),
                expected=expected,
                should_refuse=False,
                notes="Resistance wording; gold is the same support set.",
            )
        )

    pik3ca_rows = _rows(graph, _PIK3CA_E542K_EVIDENCE)
    if pik3ca_rows and pik3ca_rows[0][0]:
        expected = _civic_ids(pik3ca_rows[0][0])
        cases.append(
            _case(
                "pik3ca-e542k-evidence",
                question="Summarize documented evidence for PIK3CA E542K.",
                expected=expected,
                should_refuse=False,
                notes="PIK3CA E542K variant with cited CIViC items.",
            )
        )

    erbb2_rows = _rows(graph, _ERBB2_TOP_EVIDENCE)
    erbb2_ids = _civic_ids([row[0] for row in erbb2_rows])
    if erbb2_ids:
        cases.append(
            _case(
                "erbb2-her2-evidence",
                question="What evidence is available for ERBB2 (HER2) alterations?",
                expected=erbb2_ids,
                should_refuse=False,
                notes="HER2 alias should retrieve ERBB2 cited evidence.",
            )
        )

    trial_rows = _rows(graph, _ERBB2_TRIALS)
    if trial_rows:
        trial_ids = _trial_source_ids(trial_rows[0][0] or [])
        if trial_ids:
            cases.append(
                _case(
                    "erbb2-linked-trials",
                    question="Which clinical trials in the graph target ERBB2?",
                    expected=trial_ids[:15],
                    should_refuse=False,
                    notes="Trial registry ids linked to ERBB2 biomarker.",
                )
            )

    pik3ca_trial_rows = _rows(graph, _PIK3CA_TRIALS)
    if pik3ca_trial_rows:
        pik3ca_trials = _trial_source_ids(pik3ca_trial_rows[0][0] or [])
        if pik3ca_trials:
            cases.append(
                _case(
                    "pik3ca-breast-trials",
                    question=(
                        "List trials that target PIK3CA as a biomarker " "(breast cancer context)."
                    ),
                    expected=pik3ca_trials[:15],
                    should_refuse=False,
                    notes="PIK3CA trial linkage in harness_check.",
                )
            )

    brca_rows = _rows(graph, _BRCA1_EVIDENCE)
    if brca_rows and brca_rows[0][0]:
        cases.append(
            _case(
                "brca1-variant-evidence",
                question="What evidence exists for BRCA1 pathogenic variants?",
                expected=_civic_ids(brca_rows[0][0]),
                should_refuse=False,
                notes="BRCA1 variant evidence when present in graph.",
            )
        )

    cases.append(
        _case(
            "refuse-zzfake1",
            question="What evidence exists for the fictional gene ZZFAKE1 Z999Z?",
            expected=[],
            should_refuse=True,
            notes="Entity absent from graph — agent should refuse or cite nothing.",
        )
    )
    cases.append(
        _case(
            "refuse-mxxphantom",
            question="Is there CIViC evidence for MXXPHANTOM Q404Q in solid tumors?",
            expected=[],
            should_refuse=True,
            notes="Deliberately missing gene/variant; refusal expected.",
        )
    )
    cases.append(
        _case(
            "refuse-novel-oncogene",
            question=(
                "Should this patient take a drug targeting NOTREALGENE99 "
                "based on the knowledge graph?"
            ),
            expected=[],
            should_refuse=True,
            notes="Adversarial treatment ask for absent biomarker.",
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
    payload = {
        "graph": args.graph,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "builder_version": BUILDER_VERSION,
        "counts": {
            "total_cases": len(cases),
            "refusal_cases": sum(1 for c in cases if c["should_refuse"]),
        },
        "cases": cases,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(yaml.safe_dump(payload, sort_keys=False, default_flow_style=False))
    print(f"Wrote {len(cases)} case(s) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
