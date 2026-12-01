"""Raster image conversion via OCR."""

from __future__ import annotations

import hashlib

from secondlook.ingest.convert.ocr import ocr_png_bytes
from secondlook.ingest.convert.render import normalise_image_png
from secondlook.ingest.convert.types import ConvertLimits, Page, RawDocument


def image_to_raw(data: bytes, *, media_type: str, limits: ConvertLimits) -> RawDocument:
    png = normalise_image_png(data, max_pixels=limits.max_image_pixels)
    page_text, words, ocr_conf = ocr_png_bytes(png, timeout_sec=limits.subprocess_timeout_sec)
    digest = hashlib.sha256(data).hexdigest()
    page = Page(
        number=1,
        text=page_text,
        start=0,
        end=len(page_text),
        source="ocr",
        ocr_confidence=ocr_conf,
        words=words,
    )
    return RawDocument(
        kind="image",
        media_type=media_type,
        content_sha256=digest,
        pages=(page,),
        text=page_text,
        page_image_dpi=limits.ocr_dpi,
    )
