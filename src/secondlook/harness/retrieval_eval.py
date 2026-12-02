"""Deterministic retrieval eval: recall@k, MRR, and hit-rate over source ids."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field


def _unique_in_rank_order(retrieved_ids: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in retrieved_ids:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def score_case(
    retrieved_ids: Sequence[str],
    expected_ids: Sequence[str],
    k: int,
) -> dict[str, float | bool]:
    """Score one case. Duplicate retrieved ids count once at their first rank."""
    if not expected_ids:
        return {"recall_at_k": 0.0, "mrr": 0.0, "hit": False, "skipped": True}

    expected_set = set(expected_ids)
    ranked = _unique_in_rank_order(retrieved_ids)
    at_k = ranked[:k]
    hits_in_k = [sid for sid in at_k if sid in expected_set]
    recall_at_k = len(hits_in_k) / len(expected_set)

    mrr = 0.0
    for index, sid in enumerate(ranked, start=1):
        if sid in expected_set:
            mrr = 1.0 / index
            break

    return {
        "recall_at_k": recall_at_k,
        "mrr": mrr,
        "hit": bool(hits_in_k),
        "skipped": False,
    }


RetrieveFn = Callable[[dict], list[str]]


@dataclass(frozen=True)
class RetrievalEvalRow:
    case_id: str
    retriever: str
    k: int
    recall_at_k: float
    recall_at_5: float
    recall_at_10: float
    mrr: float
    hit: bool
    skipped: bool
    n_expected: int
    n_retrieved: int


@dataclass
class RetrievalEvalReport:
    retriever: str
    rows: list[RetrievalEvalRow] = field(default_factory=list)

    @property
    def scored_rows(self) -> list[RetrievalEvalRow]:
        return [row for row in self.rows if not row.skipped]

    @property
    def macro_recall_at_5(self) -> float:
        return _macro_mean(self.scored_rows, "recall_at_5")

    @property
    def macro_recall_at_10(self) -> float:
        return _macro_mean(self.scored_rows, "recall_at_10")

    @property
    def macro_mrr(self) -> float:
        rows = self.scored_rows
        if not rows:
            return 0.0
        return sum(row.mrr for row in rows) / len(rows)

    @property
    def hit_rate(self) -> float:
        rows = self.scored_rows
        if not rows:
            return 0.0
        return sum(1.0 for row in rows if row.hit) / len(rows)

    @property
    def skipped_count(self) -> int:
        return sum(1 for row in self.rows if row.skipped)


def _macro_mean(rows: list[RetrievalEvalRow], attr: str) -> float:
    if not rows:
        return 0.0
    return sum(getattr(row, attr) for row in rows) / len(rows)


def run_retrieval_eval(
    cases: list[dict],
    retrieve_fn: RetrieveFn,
    *,
    retriever: str,
    k: int | None = None,
) -> RetrievalEvalReport:
    report = RetrievalEvalReport(retriever=retriever)
    for case in cases:
        query = dict(case["query"])
        case_k = int(k if k is not None else query.get("k", 10))
        query["k"] = case_k
        expected = list(case.get("expected_source_ids") or [])
        retrieved = retrieve_fn(query)
        scored = score_case(retrieved, expected, case_k)
        at_5 = score_case(retrieved, expected, 5)
        at_10 = score_case(retrieved, expected, 10)
        report.rows.append(
            RetrievalEvalRow(
                case_id=str(case["id"]),
                retriever=retriever,
                k=case_k,
                recall_at_k=float(scored["recall_at_k"]),
                recall_at_5=float(at_5["recall_at_k"]),
                recall_at_10=float(at_10["recall_at_k"]),
                mrr=float(scored["mrr"]),
                hit=bool(scored["hit"]),
                skipped=bool(scored.get("skipped")),
                n_expected=len(expected),
                n_retrieved=len(retrieved),
            )
        )
    return report


def render_markdown(
    reports: Sequence[RetrievalEvalReport],
    *,
    graph: str,
    gold_path: str,
    provenance: Sequence[str] = (),
) -> str:
    lines = [
        "# Retrieval Eval Results",
        "",
        f"Graph: `{graph}`",
        f"Gold set: `{gold_path}`",
        "",
    ]
    if provenance:
        lines += ["## Run provenance", ""]
        lines += [f"- {line}" for line in provenance]
        lines += [""]

    for report in reports:
        lines += [
            f"## Retriever `{report.retriever}`",
            "",
            f"- **Macro recall@5:** {report.macro_recall_at_5:.1%}",
            f"- **Macro recall@10:** {report.macro_recall_at_10:.1%}",
            f"- **Macro MRR:** {report.macro_mrr:.3f}",
            f"- **Hit rate:** {report.hit_rate:.1%}",
            f"- **Cases scored:** {len(report.scored_rows)} "
            f"(skipped {report.skipped_count} with empty expected)",
            "",
            "| case | k | recall@k | MRR | hit |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
        for row in report.rows:
            if row.skipped:
                lines.append(f"| {row.case_id} | {row.k} | — | — | skipped |")
            else:
                lines += [
                    f"| {row.case_id} | {row.k} | {row.recall_at_k:.1%} "
                    f"| {row.mrr:.3f} | {'yes' if row.hit else 'no'} |"
                ]
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
