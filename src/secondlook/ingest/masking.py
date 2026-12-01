"""Shared page-image masking used by vision extraction and review-page storage."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from typing import Literal

from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.ocr import ocr_png_bytes
from secondlook.ingest.convert.types import RawDocument, Word
from secondlook.ingest.deid import DeidResult, deidentify

_MASK_PAD = 4
_SENSITIVE_CATEGORIES = frozenset({"NAME", "ID", "PHONE", "EMAIL", "AADHAAR", "PAN", "DOB"})
_LABEL_WITHOUT_BOX = re.compile(
    r"(?im)(patient'?s?\s*name|(?:^|(?<=\s\s)|(?<=\t)|(?<=\|))[ \t]*name|\buhid|\bmrn|"
    r"\bdob|\bdate\s*of\s*birth|\baddress|\bmobile|\bphone)\s*[:#\-]\s*\S",
)
MASK_VERSION = "ingest.masking/1"


@dataclass(frozen=True, slots=True)
class MaskedPage:
    """PNG bytes safe to persist or send to a vision model."""

    png: bytes


@dataclass(frozen=True, slots=True)
class MaskRefusal:
    reason: Literal[
        "page_deid_blocked",
        "identifier_not_maskable",
        "masking_failed",
    ]


def _raw_page_from_ocr(page_num: int, text: str, words: tuple[Word, ...]) -> RawDocument:
    from secondlook.ingest.convert.types import Page

    page = Page(
        number=page_num,
        text=text,
        start=0,
        end=len(text),
        source="ocr",
        ocr_confidence=None,
        words=words,
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return RawDocument(
        kind="text",
        media_type="text/plain",
        content_sha256=digest,
        pages=(page,),
        text=text,
        page_image_dpi=None,
    )


def line_mate_indices(words: tuple[Word, ...], indices: set[int]) -> set[int]:
    """Also mask the other words on the same OCR line as each redacted token."""
    out: set[int] = set()
    for i in indices:
        if not 0 <= i < len(words):
            continue
        y0, y1 = words[i].box[1], words[i].box[3]
        mid = (y0 + y1) / 2.0
        tol = max((y1 - y0) / 2.0, 4.0)
        out.update(j for j, w in enumerate(words) if abs((w.box[1] + w.box[3]) / 2.0 - mid) <= tol)
    return out


def _mask_png(
    png: bytes,
    words: tuple[Word, ...],
    indices: set[int],
) -> bytes:
    from PIL import Image, ImageDraw

    with Image.open(io.BytesIO(png)) as im:
        draw = ImageDraw.Draw(im)
        for idx in indices:
            if idx < 0 or idx >= len(words):
                continue
            x0, y0, x1, y1 = words[idx].box
            draw.rectangle(
                (x0 - _MASK_PAD, y0 - _MASK_PAD, x1 + _MASK_PAD, y1 + _MASK_PAD),
                fill=0,
            )
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


def _words_for_known(words: tuple[Word, ...], known: tuple[str, ...]) -> set[int]:
    if not known:
        return set()
    lowered = tuple(k.casefold() for k in known if k.strip())
    hits: set[int] = set()
    for i, w in enumerate(words):
        wt = w.text.casefold()
        for k in lowered:
            if k in wt or wt in k:
                hits.add(i)
    return hits


def _redaction_word_indices(deid_result: DeidResult) -> set[int]:
    out: set[int] = set()
    for mapping in deid_result.offset_map:
        out.update(mapping.word_indices)
    return out


def label_value_unmasked(deid_result: DeidResult, page_text: str) -> bool:
    if not _LABEL_WITHOUT_BOX.search(page_text):
        return False
    for mapping in deid_result.offset_map:
        if mapping.word_indices:
            continue
        if mapping.orig_end > mapping.orig_start:
            return True
    return False


def _masking_failed(masked_png: bytes, known: tuple[str, ...]) -> bool:
    try:
        text, _words, _conf = ocr_png_bytes(masked_png, timeout_sec=120.0)
    except ConvertError:
        return True
    doc = _raw_page_from_ocr(1, text, ())
    result = deidentify(doc, known_identifiers=known)
    if result.blocked:
        return True
    for cat in _SENSITIVE_CATEGORIES:
        if result.counts.get(cat, 0) > 0:
            return True
    lowered = text.casefold()
    for raw in known:
        token = raw.strip()
        if len(token) >= 3 and token.casefold() in lowered:
            return True
    return False


def mask_page(
    png: bytes,
    *,
    words: tuple[Word, ...],
    page_deid: DeidResult,
    ocr_text: str,
    known_identifiers: tuple[str, ...] = (),
) -> MaskedPage | MaskRefusal:
    """Apply identifier masks and verify the page is safe to store or show."""
    if page_deid.blocked:
        return MaskRefusal("page_deid_blocked")
    if label_value_unmasked(page_deid, ocr_text):
        return MaskRefusal("identifier_not_maskable")

    mask_idx = _redaction_word_indices(page_deid) | _words_for_known(words, known_identifiers)
    mask_idx |= line_mate_indices(words, mask_idx)
    masked_png = _mask_png(png, words, mask_idx)
    if _masking_failed(masked_png, known_identifiers):
        return MaskRefusal("masking_failed")
    return MaskedPage(png=masked_png)


__all__ = [
    "MASK_VERSION",
    "MaskedPage",
    "MaskRefusal",
    "label_value_unmasked",
    "line_mate_indices",
    "mask_page",
]
