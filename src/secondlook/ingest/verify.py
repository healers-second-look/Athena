"""Deterministic quote and value verification for ingest extraction."""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass

from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class SpanMatch:
    """Location of a quote inside source text."""

    start: int
    end: int
    page: int | None


def _page_for_offset(page_offsets: tuple[tuple[int, int, int], ...] | None, pos: int) -> int | None:
    if not page_offsets:
        return None
    for page_num, start, end in page_offsets:
        if start <= pos < end:
            return page_num
    return None


def _normalised_span(text: str, start: int, end: int) -> str:
    return _WS_RE.sub(" ", text[start:end]).strip().casefold()


def verify_quote(
    quote: str,
    text: str,
    *,
    page_offsets: tuple[tuple[int, int, int], ...] | None = None,
    tolerant: bool = False,
) -> SpanMatch | None:
    """Find quote in text; optional normalised or tolerant (OCR) matching."""
    if not quote or not quote.strip():
        return None

    idx = text.find(quote)
    if idx >= 0:
        return SpanMatch(
            start=idx,
            end=idx + len(quote),
            page=_page_for_offset(page_offsets, idx),
        )

    norm_quote = _WS_RE.sub(" ", quote).strip().casefold()
    if not norm_quote:
        return None

    folded = _WS_RE.sub(" ", text)
    folded_lower = folded.casefold()
    needle = norm_quote
    search_from = 0
    while True:
        hit = folded_lower.find(needle, search_from)
        if hit < 0:
            break
        orig_start = _map_folded_to_orig(text, hit)
        orig_end = _map_folded_to_orig(text, hit + len(needle))
        if orig_start is not None and orig_end is not None:
            return SpanMatch(
                start=orig_start,
                end=orig_end,
                page=_page_for_offset(page_offsets, orig_start),
            )
        search_from = hit + 1

    if not tolerant:
        return None

    return _tolerant_match(quote, text, page_offsets=page_offsets)


def _map_folded_to_orig(text: str, folded_pos: int) -> int | None:
    """Map an index in whitespace-collapsed text back to the original string."""
    fi = 0
    i = 0
    n = len(text)
    while i < n and fi < folded_pos:
        if text[i].isspace():
            while i < n and text[i].isspace():
                i += 1
            if fi > 0 and i < n:
                fi += 1
            continue
        i += 1
        fi += 1
    if fi != folded_pos:
        return None
    return i


def _tolerant_match(
    quote: str,
    text: str,
    *,
    page_offsets: tuple[tuple[int, int, int], ...] | None,
    min_ratio: float = 0.85,
    max_window_slack: int = 40,
) -> SpanMatch | None:
    norm_q = _normalised_span(quote, 0, len(quote))
    if len(norm_q) < 4:
        return None
    q_len = len(norm_q)
    max_win = min(len(text), q_len + max_window_slack)
    best: tuple[float, int, int] | None = None
    for win_len in range(q_len, max_win + 1):
        if win_len > len(text):
            break
        for start in range(0, len(text) - win_len + 1):
            chunk = _normalised_span(text, start, start + win_len)
            if not chunk:
                continue
            ratio = difflib.SequenceMatcher(None, norm_q, chunk).ratio()
            if ratio >= min_ratio and (best is None or ratio > best[0]):
                best = (ratio, start, start + win_len)
    if best is None:
        return None
    _, start, end = best
    return SpanMatch(start=start, end=end, page=_page_for_offset(page_offsets, start))


def _numeric_equal(a: object, b: object) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return False


def _string_variants(value: str) -> set[str]:
    base = _WS_RE.sub(" ", value).strip()
    out = {base.casefold()}
    gene = normalize_gene(base)
    out.add(gene.casefold())
    for form in protein_variant_forms(base):
        out.add(form.casefold())
    return out


def check_value_in_quote(value: object, quote: str) -> bool:
    """Return whether value is supported by the evidence quote text."""
    if value is None:
        return False
    q_fold = _WS_RE.sub(" ", quote).strip().casefold()
    if isinstance(value, str):
        val_gene = normalize_gene(value.strip())
        for token in re.findall(r"[A-Za-z][A-Za-z0-9\-]*", quote):
            if normalize_gene(token) == val_gene:
                return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        num_pat = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)(?!\d)")
        for m in num_pat.finditer(q_fold):
            if _numeric_equal(value, m.group(1)):
                return True
        return False
    if not isinstance(value, str):
        value = str(value)
    variants = _string_variants(value)
    return any(v in q_fold for v in variants)


def quote_sha256(quote: str) -> str:
    return hashlib.sha256(quote.encode("utf-8")).hexdigest()


__all__ = [
    "SpanMatch",
    "check_value_in_quote",
    "quote_sha256",
    "verify_quote",
]
