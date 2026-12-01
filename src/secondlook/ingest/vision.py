"""Vision extraction from masked page images with OCR verification."""

from __future__ import annotations

import hashlib
import io
import re

from secondlook.ingest._draft_build import events_to_drafts
from secondlook.ingest._model_parse import call_extraction_model
from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.ocr import ocr_png_bytes
from secondlook.ingest.convert.render import render_page_png
from secondlook.ingest.convert.types import Page, RawDocument, Word
from secondlook.ingest.deid import DeidResult, deidentify
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.extract_text import ExtractionResult, _accumulate_cost, _sum_usage
from secondlook.ingest.verify import verify_quote
from secondlook.llm.base import ChatModel, ModelCapabilityError
from secondlook.llm.routing import get_model_for_task
from secondlook.llm.trace import span
from secondlook.llm.types import ImagePart, Usage
from secondlook.synthesis.llm_client import LLMClientError

VISION_EXTRACTOR = "vision"
GENERATOR_VERSION = "ingest.vision/1"
_RENDER_DPI = 200
_MASK_PAD = 4
_OCR_CONF_MIN = 0.55

_SENSITIVE_CATEGORIES = frozenset({"NAME", "ID", "PHONE", "EMAIL", "AADHAAR", "PAN", "DOB"})
_LABEL_WITHOUT_BOX = re.compile(
    r"(?im)(patient'?s?\s*name|(?:^|(?<=\s\s)|(?<=\t)|(?<=\|))[ \t]*name|\buhid|\bmrn|"
    r"\bdob|\bdate\s*of\s*birth|\baddress|\bmobile|\bphone)\s*[:#\-]\s*\S",
)


def _raw_page_from_ocr(page_num: int, text: str, words: tuple[Word, ...]) -> RawDocument:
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
        page_image_dpi=_RENDER_DPI,
    )


def _line_mate_indices(words: tuple[Word, ...], indices: set[int]) -> set[int]:
    """Also mask the other words on the same OCR line as each redacted token
    (so a label such as "Name:" does not survive next to a blacked-out value).
    Each redacted word defines its own line: same vertical band, within half
    that word's height."""
    out: set[int] = set()
    for i in indices:
        if not 0 <= i < len(words):
            continue
        y0, y1 = words[i].box[1], words[i].box[3]
        mid = (y0 + y1) / 2.0
        tol = max((y1 - y0) / 2.0, 4.0)
        out.update(j for j, w in enumerate(words) if abs((w.box[1] + w.box[3]) / 2.0 - mid) <= tol)
    return out


def _deid_to_orig(deid_result: DeidResult, pos: int) -> int:
    """Map an offset in de-identified page text back to the OCR text it came
    from, so a quote matched in de-identified text finds the right word boxes."""
    shift = 0
    for m in sorted(deid_result.offset_map, key=lambda m: m.deid_start):
        if pos < m.deid_start:
            break
        if pos < m.deid_end:
            return m.orig_start
        shift += (m.orig_end - m.orig_start) - (m.deid_end - m.deid_start)
    return pos + shift


def _event_page(event: dict, batch: list[tuple[int, str, tuple[Word, ...], DeidResult]]) -> int:
    """Which page of the batch an event belongs to: the page the model named,
    else the first page where one of its quotes verifies, else the first page."""
    pages_in_batch = [b[0] for b in batch]
    named: list[int] = []
    for spec in (event.get("fields") or {}).values():
        if isinstance(spec, dict) and isinstance(spec.get("page"), int):
            named.append(spec["page"])
    for page in named:
        if page in pages_in_batch:
            return page
    for page_num, deid_text, _words, _d in batch:
        for spec in (event.get("fields") or {}).values():
            if isinstance(spec, dict) and isinstance(spec.get("quote"), str):
                if verify_quote(spec["quote"], deid_text, tolerant=True):
                    return page_num
    return pages_in_batch[0]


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


def _label_value_unmasked(deid_result: DeidResult, page_text: str) -> bool:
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


def _union_box(
    words: tuple[Word, ...],
    match_start: int,
    match_end: int,
) -> tuple[float, float, float, float] | None:
    boxes = [w.box for w in words if w.start < match_end and w.end > match_start]
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    return (x0, y0, x1, y1)


def extract_from_images(
    raw: RawDocument,
    deid: DeidResult,
    document_type: str,
    *,
    data: bytes,
    known_identifiers: tuple[str, ...] = (),
    model: ChatModel | None = None,
    max_pages: int = 10,
    pages_per_call: int = 4,
    generator_version: str = GENERATOR_VERSION,
) -> ExtractionResult:
    """Extract events from masked page renders; skip pages that fail safety gates."""
    dropped: dict[str, int] = {}
    usage: Usage | None = None
    cost: float | None = None
    all_drafts: list[ProposalDraft] = []

    try:
        resolved = model if model is not None else get_model_for_task("intake_vision")
    except LLMClientError:
        dropped["no_vision_route"] = dropped.get("no_vision_route", 0) + 1
        return ExtractionResult(drafts=(), dropped=dropped, usage=None, cost_usd=None)

    if not resolved.capabilities.vision:
        dropped["vision_not_supported"] = dropped.get("vision_not_supported", 0) + 1
        return ExtractionResult(drafts=(), dropped=dropped, usage=None, cost_usd=None)

    pages_sent = 0
    pages_skipped = 0
    page_bodies: list[tuple[int, str, tuple[Word, ...], DeidResult]] = []
    masked_by_page: dict[int, bytes] = {}

    for page in raw.pages[:max_pages]:
        try:
            png = render_page_png(
                data,
                page.number,
                media_type=raw.media_type,
                dpi=_RENDER_DPI,
            )
        except ConvertError:
            dropped["render_failed"] = dropped.get("render_failed", 0) + 1
            pages_skipped += 1
            continue

        try:
            ocr_text, words, mean_conf = ocr_png_bytes(png, timeout_sec=120.0)
        except ConvertError:
            dropped["ocr_failed"] = dropped.get("ocr_failed", 0) + 1
            pages_skipped += 1
            continue

        if mean_conf is not None and mean_conf < _OCR_CONF_MIN:
            dropped["ocr_low_confidence"] = dropped.get("ocr_low_confidence", 0) + 1
            pages_skipped += 1
            continue

        page_doc = _raw_page_from_ocr(page.number, ocr_text, words)
        page_deid = deidentify(page_doc, known_identifiers=known_identifiers)
        if page_deid.blocked:
            dropped["page_deid_blocked"] = dropped.get("page_deid_blocked", 0) + 1
            pages_skipped += 1
            continue
        if _label_value_unmasked(page_deid, ocr_text):
            dropped["identifier_not_maskable"] = dropped.get("identifier_not_maskable", 0) + 1
            pages_skipped += 1
            continue

        mask_idx = _redaction_word_indices(page_deid) | _words_for_known(words, known_identifiers)
        mask_idx |= _line_mate_indices(words, mask_idx)
        masked_png = _mask_png(png, words, mask_idx)
        if _masking_failed(masked_png, known_identifiers):
            dropped["masking_failed"] = dropped.get("masking_failed", 0) + 1
            pages_skipped += 1
            continue

        page_bodies.append((page.number, str(page_deid.text), words, page_deid))
        masked_by_page[page.number] = masked_png
        pages_sent += 1

    prompt_name = f"ingest.vision.{document_type}"
    with span("ingest", "extract_vision", document_type=document_type) as ingest_span:
        for start in range(0, len(page_bodies), pages_per_call):
            batch = page_bodies[start : start + pages_per_call]
            images = tuple(
                ImagePart(data=masked_by_page[pnum], media_type="image/png")
                for pnum, _t, _w, _d in batch
            )
            page_list = ", ".join(str(p[0]) for p in batch)
            user_text = f"Document type: {document_type}. Pages: {page_list}."

            try:
                events, fail_reason, responses = call_extraction_model(
                    resolved,
                    prompt_name=prompt_name,
                    user_body=user_text,
                    images=images,
                )
            except ModelCapabilityError:
                dropped["vision_not_supported"] = dropped.get("vision_not_supported", 0) + 1
                break

            for resp in responses:
                usage = _sum_usage(usage, resp.usage)
                cost = _accumulate_cost(cost, resp)

            if events is None:
                dropped[fail_reason or "unparseable_model_output"] = (
                    dropped.get(fail_reason or "unparseable_model_output", 0) + 1
                )
                continue

            for page_num, deid_text, words, page_deid in batch:
                page_events = [ev for ev in events if _event_page(ev, batch) == page_num]
                if not page_events:
                    continue
                box_map: dict[tuple[str, str], tuple[float, float, float, float]] = {}
                for ev in page_events:
                    et = ev.get("event_type", "")
                    for fname, spec in (ev.get("fields") or {}).items():
                        if not isinstance(spec, dict):
                            continue
                        quote = spec.get("quote")
                        if not isinstance(quote, str):
                            continue
                        match = verify_quote(
                            quote,
                            deid_text,
                            page_offsets=((page_num, 0, len(deid_text)),),
                            tolerant=True,
                        )
                        if match:
                            box = _union_box(
                                words,
                                _deid_to_orig(page_deid, match.start),
                                _deid_to_orig(page_deid, match.end),
                            )
                            if box:
                                box_map[(et, fname)] = box

                drafts = events_to_drafts(
                    page_events,
                    source_text=deid_text,
                    page_offsets=((page_num, 0, len(deid_text)),),
                    tolerant_quotes=True,
                    extractor=VISION_EXTRACTOR,
                    generator_version=generator_version,
                    dropped=dropped,
                    default_page=page_num,
                    box_for_field=box_map,
                )
                all_drafts.extend(drafts)

        if ingest_span is not None:
            ingest_span.attributes["pages_sent"] = pages_sent
            ingest_span.attributes["pages_skipped"] = pages_skipped
            ingest_span.attributes["drafts"] = len(all_drafts)
            ingest_span.attributes["dropped"] = sum(dropped.values())

    return ExtractionResult(
        drafts=tuple(all_drafts),
        dropped=dropped,
        usage=usage,
        cost_usd=cost,
    )


__all__ = ["GENERATOR_VERSION", "VISION_EXTRACTOR", "extract_from_images"]
