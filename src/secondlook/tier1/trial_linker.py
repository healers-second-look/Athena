"""Link Trial nodes to Disease, Gene, and Drug nodes the signal layer already queries.

Precision over recall: condition matching is exact equality after normalisation
(casefold, collapsed whitespace, end punctuation stripped) — never substring.
Gene mentions require whole-word matches (regex word boundaries) in the brief
title or inclusion-criteria lines only; exclusion and unknown lines are ignored.
Mentions marked negative ("HER2-negative", "HR+/HER2-"), drug-class names
("CDK4/6 inhibitor") and HER2 in triple-negative lines are not targets.
Drug links require normalised equality between a trial intervention and a graph
Drug name.

No LLM, no network. Run after the ClinicalTrials.gov loader:
    python -m secondlook.tier1.trial_linker
    python -m secondlook.tier1.trial_linker --dry-run
"""

from __future__ import annotations

import argparse
import logging
import re
import string
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

from secondlook.tier1.criteria_extraction import split_criteria
from secondlook.tier1.graph_schema import INVESTIGATES, RECRUITS_FOR, TARGETS_BIOMARKER
from secondlook.tier1.normalize import GENE_ALIASES

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).parent / "config" / "trials_scope.yaml"
LINKER_VERSION = "2"
SOURCE_NAME = "trial_linker"
MATCHED_TEXT_MAX = 300

_LABEL_FOR_EDGE = {
    RECRUITS_FOR: "Disease",
    TARGETS_BIOMARKER: "Gene",
    INVESTIGATES: "Drug",
}

_KEY_PROP = {
    RECRUITS_FOR: "name",
    TARGETS_BIOMARKER: "symbol",
    INVESTIGATES: "name",
}


@dataclass(frozen=True)
class Link:
    edge_type: str
    trial_id: str
    target_label: str
    target_key: str
    basis: str
    matched_text: str


@dataclass
class LinkSummary:
    trials_scanned: int = 0
    planned: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    written: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def note_planned(self, edge_type: str, count: int = 1) -> None:
        self.planned[edge_type] += count

    def note_written(self, edge_type: str, count: int = 1) -> None:
        self.written[edge_type] += count

    def render(self) -> str:
        lines = [f"trials scanned : {self.trials_scanned}"]
        for edge in (RECRUITS_FOR, TARGETS_BIOMARKER, INVESTIGATES):
            p = self.planned.get(edge, 0)
            w = self.written.get(edge, 0)
            lines.append(f"{edge:<20} planned {p:>5}  written {w:>5}")
        return "\n".join(lines)


def load_synonyms(path: Path = CONFIG_PATH) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    synonyms = raw.get("synonyms") or {}
    out: dict[str, list[str]] = {}
    for doid, extras in synonyms.items():
        if extras:
            out[str(doid)] = [str(x) for x in extras]
    return out


def _normalize_term(text: str) -> str:
    collapsed = " ".join(str(text).split()).casefold()
    return collapsed.strip(string.punctuation + " ")


def _truncate(text: str, limit: int = MATCHED_TEXT_MAX) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _disease_lookup(
    diseases: list[dict], synonyms: dict[str, list[str]]
) -> dict[str, tuple[str, str]]:
    """Normalised term -> (canonical disease name, doid)."""
    lookup: dict[str, tuple[str, str]] = {}
    for disease in diseases:
        name = disease.get("name")
        doid = disease.get("doid")
        if not name:
            continue
        doid_s = str(doid) if doid is not None else ""
        lookup[_normalize_term(name)] = (str(name), doid_s)
        for syn in synonyms.get(doid_s, []):
            lookup[_normalize_term(syn)] = (str(name), doid_s)
    return lookup


def _gene_patterns(genes: list[str]) -> dict[str, list[re.Pattern[str]]]:
    """Canonical symbol -> compiled patterns for symbol and curated aliases."""
    patterns: dict[str, list[re.Pattern[str]]] = {}
    for symbol in genes:
        if len(symbol) < 3:
            continue
        tokens = {symbol}
        for alias, canonical in GENE_ALIASES.items():
            if canonical == symbol:
                tokens.add(alias)
        patterns[symbol] = [re.compile(rf"\b{re.escape(tok)}\b") for tok in tokens]
    return patterns


# Each gene mention is classified by the text right around it:
#   negative -- "HER2-negative", "HR+/HER2-", "(HER-2) negative", "HER-2/neu negative",
#               "Receptor 2 Negative (HER2)"
#   neutral  -- "HER2 status will be determined", drug classes like "CDK4/6 inhibitor"
#   positive -- everything else ("HER2+", "HER2-positive", "PIK3CA-mutant", "HER2 expression")
# A text makes the trial a target only if it has a positive mention and no
# negative one: one sentence that also says "HER2-" is not evidence of targeting.
_NEGATIVE_SUFFIX = re.compile(
    r"^[)\]]?(?:/neu)?\s*[-\u2013\u2212]?\s*(?:negative|neg\b)"  # ...negative
    r"|^[)\]]?[-\u2013\u2212](?!\w)",  # trailing minus: "HER2-" / "HER2- "
    re.IGNORECASE,
)
_NEGATIVE_PREFIX = re.compile(r"negative\s*[(\[]?\s*$", re.IGNORECASE)
_NEUTRAL_SUFFIX = re.compile(r"^/\d|^\s+(?:status|testing|test)\b", re.IGNORECASE)
# Triple-negative disease is HER2-negative by definition, so a line about it
# never makes a trial an ERBB2 target, however HER2 is mentioned in it.
_TRIPLE_NEGATIVE = re.compile(r"triple[\s-]*negative|\bTNBC\b", re.IGNORECASE)
_NEGATED_BY_TRIPLE_NEGATIVE = frozenset({"ERBB2"})


def _mention_polarity(text: str, start: int, end: int) -> str:
    after = text[end:]
    if _NEGATIVE_SUFFIX.match(after) or _NEGATIVE_PREFIX.search(text[max(0, start - 30) : start]):
        return "negative"
    if _NEUTRAL_SUFFIX.match(after):
        return "neutral"
    return "positive"


def _positive_mention(symbol: str, pats: list[re.Pattern[str]], text: str) -> bool:
    """True when `text` names the gene as a target and never as negative."""
    if symbol in _NEGATED_BY_TRIPLE_NEGATIVE and _TRIPLE_NEGATIVE.search(text):
        return False
    polarities = {
        _mention_polarity(text, m.start(), m.end()) for pat in pats for m in pat.finditer(text)
    }
    return "positive" in polarities and "negative" not in polarities


def _normalize_intervention(name: str) -> str:
    return " ".join(name.split()).casefold()


def plan_links(
    trial: dict,
    diseases: list[dict],
    genes: list[str],
    drugs: list[str],
    synonyms: dict[str, list[str]],
) -> list[Link]:
    """Pure planning: which edges to write for one trial."""
    trial_id = str(trial.get("registry_id") or "")
    if not trial_id:
        return []

    links: list[Link] = []
    seen: set[tuple[str, str, str]] = set()

    def add(edge_type: str, target_key: str, basis: str, matched_text: str) -> None:
        key = (edge_type, trial_id, target_key)
        if key in seen:
            return
        seen.add(key)
        label = _LABEL_FOR_EDGE[edge_type]
        links.append(
            Link(
                edge_type=edge_type,
                trial_id=trial_id,
                target_label=label,
                target_key=target_key,
                basis=basis,
                matched_text=_truncate(matched_text),
            )
        )

    disease_lookup = _disease_lookup(diseases, synonyms)
    for condition in trial.get("conditions") or []:
        norm = _normalize_term(str(condition))
        hit = disease_lookup.get(norm)
        if hit:
            add(RECRUITS_FOR, hit[0], "condition", str(condition))

    drug_names = {_normalize_intervention(d) for d in drugs}
    for intervention in trial.get("interventions") or []:
        norm = _normalize_intervention(str(intervention))
        if norm in drug_names:
            for drug in drugs:
                if _normalize_intervention(drug) == norm:
                    add(INVESTIGATES, drug, "intervention", str(intervention))
                    break

    gene_patterns = _gene_patterns(genes)
    biomarker_basis: dict[str, str] = {}
    biomarker_text: dict[str, str] = {}

    title = trial.get("brief_title") or ""
    if title:
        for symbol, pats in gene_patterns.items():
            if symbol in biomarker_basis:
                continue
            if _positive_mention(symbol, pats, title):
                biomarker_basis[symbol] = "title"
                biomarker_text[symbol] = title

    criteria = trial.get("eligibility_criteria") or ""
    if criteria:
        for section, line in split_criteria(criteria):
            if section != "inclusion":
                continue
            for symbol, pats in gene_patterns.items():
                if symbol in biomarker_basis:
                    continue
                if _positive_mention(symbol, pats, line):
                    biomarker_basis[symbol] = "inclusion_criteria"
                    biomarker_text[symbol] = line

    for symbol, basis in biomarker_basis.items():
        add(TARGETS_BIOMARKER, symbol, basis, biomarker_text[symbol])

    return links


def write_links(graph, links: list[Link], *, linked_at: str | None = None) -> int:
    """Idempotent MERGE of trial edges; endpoints must already exist."""
    stamp = linked_at or datetime.now(UTC).isoformat()
    written = 0
    for link in links:
        key_prop = _KEY_PROP[link.edge_type]
        props = {
            "basis": link.basis,
            "matched_text": link.matched_text,
            "source": SOURCE_NAME,
            "source_version": LINKER_VERSION,
            "linked_at": stamp,
        }
        cypher = (
            f"MATCH (t:Trial {{registry_id: $trial_id}})\n"
            f"MATCH (n:{link.target_label} {{{key_prop}: $target_key}})\n"
            f"MERGE (t)-[r:{link.edge_type}]->(n)\n"
            f"SET r += $props"
        )
        graph.query(
            cypher,
            params={"trial_id": link.trial_id, "target_key": link.target_key, "props": props},
        )
        written += 1
    return written


def clear_links(graph) -> None:
    """Delete every edge this linker wrote, before a full rebuild.

    MERGE alone only ever adds: an edge that no longer qualifies (a trial's
    criteria changed, or the matching rules were tightened) would otherwise
    stay in the graph forever. Linking is deterministic, so rebuilding from
    scratch is exact. Edges from any other source are untouched.
    """
    graph.query(
        "MATCH (:Trial)-[r]->() WHERE r.source = $source DELETE r",
        params={"source": SOURCE_NAME},
    )


def _read_graph_entities(graph) -> tuple[list[dict], list[dict], list[str], list[str]]:
    trial_rows = graph.query(
        "MATCH (t:Trial) RETURN t.registry_id, t.brief_title, t.conditions, "
        "t.eligibility_criteria, t.interventions"
    )
    disease_rows = graph.query("MATCH (d:Disease) RETURN d.name, d.doid")
    gene_rows = graph.query("MATCH (g:Gene) RETURN g.symbol")
    drug_rows = graph.query("MATCH (d:Drug) RETURN d.name")

    def rows(result, keys: list[str]) -> list[dict]:
        raw = getattr(result, "result_set", None) or []
        out: list[dict] = []
        for row in raw:
            item = {keys[i]: row[i] for i in range(min(len(keys), len(row)))}
            out.append(item)
        return out

    trials = rows(
        trial_rows,
        [
            "registry_id",
            "brief_title",
            "conditions",
            "eligibility_criteria",
            "interventions",
        ],
    )
    diseases = rows(disease_rows, ["name", "doid"])
    genes = [r["symbol"] for r in rows(gene_rows, ["symbol"]) if r.get("symbol")]
    drugs = [r["name"] for r in rows(drug_rows, ["name"]) if r.get("name")]
    return trials, diseases, genes, drugs


def run_link(
    graph,
    *,
    dry_run: bool = False,
    synonyms: dict[str, list[str]] | None = None,
    config_path: Path = CONFIG_PATH,
) -> LinkSummary:
    synonyms = synonyms if synonyms is not None else load_synonyms(config_path)
    trials, diseases, genes, drugs = _read_graph_entities(graph)
    summary = LinkSummary(trials_scanned=len(trials))
    all_links: list[Link] = []

    for trial in trials:
        trial_payload = {
            "registry_id": trial.get("registry_id"),
            "brief_title": trial.get("brief_title"),
            "conditions": trial.get("conditions") or [],
            "eligibility_criteria": trial.get("eligibility_criteria") or "",
            "interventions": trial.get("interventions") or [],
        }
        planned = plan_links(trial_payload, diseases, genes, drugs, synonyms)
        for link in planned:
            summary.note_planned(link.edge_type)
        all_links.extend(planned)

    if dry_run:
        return summary

    clear_links(graph)
    write_links(graph, all_links)
    for link in all_links:
        summary.note_written(link.edge_type)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="plan links only, do not write")
    parser.add_argument("--graph", help="FalkorDB graph name (passed to connect_graph)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    from secondlook.tier1.graph_connection import connect_graph

    graph = connect_graph(args.graph)
    summary = run_link(graph, dry_run=args.dry_run)
    print(summary.render())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
