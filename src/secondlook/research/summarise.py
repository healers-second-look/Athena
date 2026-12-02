"""Answer a general clinical question from a handful of PubMed abstracts.

Nothing here sees a patient: the only inputs are the doctor's (de-identified) question and
public abstracts. The model is told to answer only from the numbered abstracts; afterwards
every sentence is checked deterministically, so an uncited sentence, or one citing a
number that does not exist, never reaches the doctor.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from secondlook.llm.base import ChatModel
from secondlook.llm.types import GenerationParams, Message
from secondlook.synthesis.llm_client import LLMClientError

MAX_PAPERS = 8
MAX_ABSTRACT_CHARS = 1500
PUBMED_URL = "https://pubmed.ncbi.nlm.nih.gov/{pmid}/"

_QUERY_SYSTEM = (
    "You turn a clinician's question into a PubMed search query. Reply with ONE line only: "
    "3 to 8 key medical terms joined by AND (use OR inside parentheses for synonyms). "
    "No explanation, no quotes around the whole line."
)
_SUMMARY_SYSTEM = (
    "You summarise medical literature for a clinician. Answer ONLY from the numbered "
    "abstracts provided. Write 3 to 6 short sentences. Every sentence must end with the "
    "number(s) of the abstract(s) it relies on, like [1] or [2][3]. Do not add facts that "
    "are not in the abstracts. Do not recommend a treatment for any patient; describe what "
    "the papers report. If the abstracts do not answer the question, reply with exactly: "
    "NOT_ENOUGH_EVIDENCE"
)
_CITE = re.compile(r"\[(\d+)\]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[])|\n+")
_STOP = frozenset(
    "a an and are as at be but by can do does for from how in is it of on or the to what when "
    "which who with about after before during should could would there their this that "
    "current latest".split()
)


@dataclass(frozen=True)
class SummaryClaim:
    text: str
    source_ids: tuple[str, ...]


@dataclass
class ResearchAnswer:
    claims: list[SummaryClaim] = field(default_factory=list)
    sources: dict[str, dict] = field(default_factory=dict)
    refusal: str | None = None
    dropped: list[dict] = field(default_factory=list)
    query: str = ""


def fallback_query(question: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9\-]+", question) if w.lower() not in _STOP]
    return " ".join(words[:8])


def build_query(model: ChatModel, question: str) -> str:
    """One cheap model call; falls back to the question's key words if it fails or is empty."""
    try:
        reply = model.generate(
            [Message("system", _QUERY_SYSTEM), Message("user", question)],
            params=GenerationParams(temperature=0.0, max_tokens=1500),
        ).text
    except LLMClientError:
        return fallback_query(question)
    line = next((ln.strip() for ln in reply.splitlines() if ln.strip()), "")
    line = line.strip("`\"' ")
    balanced = line.count("(") == line.count(")")
    return line if balanced and 3 <= len(line) <= 300 else fallback_query(question)


def _paper_block(index: int, paper: dict) -> str:
    abstract = (paper.get("abstract") or "")[:MAX_ABSTRACT_CHARS]
    head = f"[{index}] {paper.get('title') or 'Untitled'} ({paper.get('journal') or 'journal n/a'}"
    head += f", {paper.get('year') or 'year n/a'})"
    return f"{head}\n{abstract}"


def _source_view(paper: dict) -> dict:
    pmid = str(paper["pmid"])
    abstract = paper.get("abstract") or ""
    return {
        "kind": "paper",
        "title": paper.get("title") or f"PubMed {pmid}",
        "summary": abstract[:600] + ("…" if len(abstract) > 600 else ""),
        "citation_url": PUBMED_URL.format(pmid=pmid),
        "found_by": f"PubMed {paper.get('journal') or ''} {paper.get('year') or ''}".strip(),
    }


def parse_claims(text: str, n_papers: int) -> tuple[list[tuple[str, list[int]]], list[dict]]:
    """Split the reply into sentences; keep only those citing at least one valid number."""
    kept: list[tuple[str, list[int]]] = []
    dropped: list[dict] = []
    for raw in _SENTENCE_SPLIT.split(text.strip()):
        sentence = raw.strip().lstrip("-*• ").strip()
        if len(sentence) < 12:
            continue
        numbers = [int(m) for m in _CITE.findall(sentence)]
        if not numbers:
            dropped.append({"reason": "uncited", "text": sentence})
        elif any(not 1 <= n <= n_papers for n in numbers):
            dropped.append({"reason": "unknown_citation", "text": sentence})
        else:
            cleaned = _CITE.sub("", sentence).strip()
            cleaned = re.sub(r"\s+([.,;])", r"\1", cleaned)
            kept.append((cleaned, sorted(set(numbers))))
    return kept, dropped


def summarise_papers(
    model: ChatModel,
    question: str,
    papers: list[dict],
    *,
    query: str = "",
) -> ResearchAnswer:
    usable = [p for p in papers if p.get("abstract")][:MAX_PAPERS]
    if not usable:
        return ResearchAnswer(refusal="no_papers", query=query)
    blocks = "\n\n".join(_paper_block(i, p) for i, p in enumerate(usable, start=1))
    reply = model.generate(
        [
            Message("system", _SUMMARY_SYSTEM),
            Message("user", f"Question: {question}\n\nAbstracts:\n\n{blocks}"),
        ],
        params=GenerationParams(temperature=0.1, max_tokens=3000),
    ).text
    if "NOT_ENOUGH_EVIDENCE" in reply:
        return ResearchAnswer(refusal="not_answered_by_papers", query=query)
    kept, dropped = parse_claims(reply, len(usable))
    if not kept:
        return ResearchAnswer(refusal="not_answered_by_papers", dropped=dropped, query=query)
    sources: dict[str, dict] = {}
    claims: list[SummaryClaim] = []
    for text, numbers in kept:
        ids = []
        for n in numbers:
            paper = usable[n - 1]
            sid = f"pubmed:{paper['pmid']}"
            sources[sid] = _source_view(paper)
            ids.append(sid)
        claims.append(SummaryClaim(text=text, source_ids=tuple(ids)))
    return ResearchAnswer(claims=claims, sources=sources, dropped=dropped, query=query)


def answer_general_question(
    model: ChatModel,
    question: str,
    *,
    search: Callable[[str, int], list[dict]],
) -> ResearchAnswer:
    """Question -> PubMed query -> abstracts -> cited summary."""
    query = build_query(model, question)
    papers = search(query, MAX_PAPERS * 2)
    if not papers:
        simple = fallback_query(question)
        if simple and simple != query:
            query = simple
            papers = search(query, MAX_PAPERS * 2)
    return summarise_papers(model, question, papers, query=query)
