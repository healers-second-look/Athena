"""Plain UTF-8 text to RawDocument."""

from __future__ import annotations

import hashlib

from secondlook.ingest.convert.types import Page, RawDocument


def text_to_raw(text: str, *, media_type: str) -> RawDocument:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    page = Page(
        number=1,
        text=text,
        start=0,
        end=len(text),
        source="text_layer",
        ocr_confidence=None,
        words=(),
    )
    return RawDocument(
        kind="text",
        media_type=media_type,
        content_sha256=digest,
        pages=(page,),
        text=text,
        page_image_dpi=None,
    )
