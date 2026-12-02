"""Give text-extracted facts an evidence box on the stored page image.

Facts read from the document text only know *where in the text* their quote is. The
review screen draws a box on the page, so the quote is located again among the OCR
words of the page it came from. Matching is on whole tokens (case and punctuation
ignored), so a quote that cannot be found simply gets no box. It is never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from secondlook.ingest.convert.types import Word
from secondlook.ingest.drafts import ProposalDraft

_TOKEN = re.compile(r"[a-z0-9]+")
_PLACEHOLDER = re.compile(r"\[[A-Z_ ]+\]")
_MIN_TOKENS = 1
_MIN_MATCH = 0.8


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_PLACEHOLDER.sub(" ", text).lower())


def _word_tokens(words: tuple[Word, ...]) -> list[tuple[str, Word]]:
    out: list[tuple[str, Word]] = []
    for word in words:
        for tok in _TOKEN.findall(word.text.lower()):
            out.append((tok, word))
    return out


def locate_box(
    quote: str,
    words: tuple[Word, ...],
    *,
    scale: float = 1.0,
) -> tuple[float, float, float, float] | None:
    """Union box of the word run that best matches `quote`, or None."""
    want = _tokens(quote)
    if len(want) < _MIN_TOKENS:
        return None
    have = _word_tokens(words)
    n = len(want)
    if len(have) < n:
        return None
    best_run, best_score = None, 0.0
    for i in range(len(have) - n + 1):
        window = have[i : i + n]
        hits = sum(1 for (tok, _), w in zip(window, want, strict=True) if tok == w)
        score = hits / n
        # A run must start and end on a matching token to avoid drifting boxes.
        if window[0][0] != want[0] or window[-1][0] != want[-1]:
            continue
        if score > best_score:
            best_run, best_score = window, score
            if score == 1.0:
                break
    if best_run is None or best_score < _MIN_MATCH:
        return None
    boxes = [w.box for _, w in best_run]
    return (
        min(b[0] for b in boxes) * scale,
        min(b[1] for b in boxes) * scale,
        max(b[2] for b in boxes) * scale,
        max(b[3] for b in boxes) * scale,
    )


def attach_text_boxes(
    drafts: Iterable[ProposalDraft],
    deid_text: str,
    page_words: dict[int, tuple[Word, ...]],
    *,
    scale: float,
) -> int:
    """Add a `box` to verified text spans that lack one. Returns how many were added."""
    added = 0
    for draft in drafts:
        for span in draft.evidence_spans.values():
            if span.get("box") or not span.get("verified"):
                continue
            start, end, page = span.get("start"), span.get("end"), span.get("page")
            words = page_words.get(page) if isinstance(page, int) else None
            if not words or not isinstance(start, int) or not isinstance(end, int) or end <= start:
                continue
            box = locate_box(deid_text[start:end], words, scale=scale)
            if box:
                span["box"] = box
                added += 1
    return added


__all__ = ["attach_text_boxes", "locate_box"]
