"""Persist masked review-page images at ingest (separate from vision model DPI)."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from secondlook.case.models import SourceDocumentPage
from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.ocr import ocr_png_bytes
from secondlook.ingest.convert.render import render_page_png
from secondlook.ingest.convert.types import RawDocument, Word
from secondlook.ingest.deid import deidentify
from secondlook.ingest.masking import MASK_VERSION, MaskRefusal, mask_page

STORE_DPI = 150
EVIDENCE_RENDER_DPI = 200
MAX_PAGES = 20
MAX_BYTES = 600 * 1024
MAX_LONG_SIDE = 1600
_WEBP_QUALITY = 70
_OCR_CONF_MIN = 0.55


def _raw_page_from_ocr(page_num: int, text: str, words: tuple[Word, ...]) -> RawDocument:
    from hashlib import sha256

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
    digest = sha256(text.encode("utf-8")).hexdigest()
    return RawDocument(
        kind="text",
        media_type="text/plain",
        content_sha256=digest,
        pages=(page,),
        text=text,
        page_image_dpi=STORE_DPI,
    )


def _encode_image(png: bytes) -> tuple[bytes, str, int, int, float]:
    from PIL import Image, features

    with Image.open(io.BytesIO(png)) as im:
        w, h = im.size
        long_side = max(w, h)
        scale_down = 1.0
        if long_side > MAX_LONG_SIDE:
            scale_down = MAX_LONG_SIDE / float(long_side)
            new_size = (max(1, int(w * scale_down)), max(1, int(h * scale_down)))
            im = im.resize(new_size, Image.Resampling.LANCZOS)
            w, h = im.size

        use_webp = features.check("webp")
        buf = io.BytesIO()
        if use_webp:
            im.save(buf, format="WEBP", quality=_WEBP_QUALITY, method=4)
            media_type = "image/webp"
        else:
            im.save(buf, format="PNG", optimize=True)
            media_type = "image/png"

        data = buf.getvalue()
        if len(data) > MAX_BYTES and use_webp:
            for quality in (60, 50, 40):
                buf = io.BytesIO()
                im.save(buf, format="WEBP", quality=quality, method=4)
                data = buf.getvalue()
                if len(data) <= MAX_BYTES:
                    break

        coord_scale = (STORE_DPI / float(EVIDENCE_RENDER_DPI)) * scale_down
        return data, media_type, w, h, coord_scale


def persist_review_page_images(
    session: Session,
    document_id: uuid.UUID,
    *,
    data: bytes,
    raw: RawDocument,
    known_identifiers: tuple[str, ...] = (),
    collect_words: dict[int, tuple[Word, ...]] | None = None,
) -> dict[str, int]:
    """Render, mask, and store page images. Returns refusal reason counts.

    `collect_words`, when given, receives the OCR words of each *stored* page in the
    200 dpi coordinate space the evidence boxes use.
    """
    if not hasattr(session, "get") or not hasattr(session, "add"):
        return {}
    if raw.kind == "text":
        return {}

    refusals: dict[str, int] = {}
    kinds_with_pages = {"pdf_digital", "pdf_scanned", "image"}
    if raw.kind not in kinds_with_pages:
        return {}

    for page in raw.pages[:MAX_PAGES]:
        try:
            png = render_page_png(
                data,
                page.number,
                media_type=raw.media_type,
                dpi=STORE_DPI,
            )
        except ConvertError:
            refusals["render_failed"] = refusals.get("render_failed", 0) + 1
            continue

        try:
            ocr_text, words, mean_conf = ocr_png_bytes(png, timeout_sec=120.0)
        except ConvertError:
            refusals["ocr_failed"] = refusals.get("ocr_failed", 0) + 1
            continue

        if mean_conf is not None and mean_conf < _OCR_CONF_MIN:
            refusals["ocr_low_confidence"] = refusals.get("ocr_low_confidence", 0) + 1
            continue

        page_doc = _raw_page_from_ocr(page.number, ocr_text, words)
        page_deid = deidentify(page_doc, known_identifiers=known_identifiers)
        masked = mask_page(
            png,
            words=words,
            page_deid=page_deid,
            ocr_text=ocr_text,
            known_identifiers=known_identifiers,
        )
        if isinstance(masked, MaskRefusal):
            refusals[masked.reason] = refusals.get(masked.reason, 0) + 1
            continue

        encoded, media_type, width, height, coord_scale = _encode_image(masked.png)
        if len(encoded) > MAX_BYTES:
            refusals["image_too_large"] = refusals.get("image_too_large", 0) + 1
            continue

        existing = session.get(SourceDocumentPage, (document_id, page.number))
        if existing is not None:
            existing.media_type = media_type
            existing.image = encoded
            existing.width = width
            existing.height = height
            existing.coord_scale = coord_scale
            existing.mask_version = MASK_VERSION
        else:
            session.add(
                SourceDocumentPage(
                    document_id=document_id,
                    page_number=page.number,
                    media_type=media_type,
                    image=encoded,
                    width=width,
                    height=height,
                    coord_scale=coord_scale,
                    mask_version=MASK_VERSION,
                    created_at=datetime.now(UTC),
                )
            )
        session.flush()
        if collect_words is not None:
            ratio = EVIDENCE_RENDER_DPI / float(STORE_DPI)
            collect_words[page.number] = tuple(
                Word(
                    text=w.text,
                    start=w.start,
                    end=w.end,
                    box=tuple(c * ratio for c in w.box),  # type: ignore[arg-type]
                    conf=w.conf,
                )
                for w in words
            )

    return refusals


__all__ = [
    "EVIDENCE_RENDER_DPI",
    "STORE_DPI",
    "persist_review_page_images",
]
