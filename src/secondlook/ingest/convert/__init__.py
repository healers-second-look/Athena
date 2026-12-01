"""Convert uploaded bytes into a RawDocument."""

from __future__ import annotations

from secondlook.ingest.convert.detect import detect_media_type
from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.image_convert import image_to_raw
from secondlook.ingest.convert.pdf_convert import pdf_to_raw
from secondlook.ingest.convert.render import render_page_png
from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.convert.types import ConvertLimits, RawDocument


def convert(
    data: bytes,
    *,
    filename: str | None = None,
    media_type: str | None = None,
    limits: ConvertLimits | None = None,
) -> RawDocument:
    """Detect media type, enforce limits, and extract page-level text."""
    _ = filename  # detection uses magic bytes only
    lim = limits or ConvertLimits()
    if len(data) > lim.max_bytes:
        raise ConvertError("input exceeds size limit")

    detected = detect_media_type(data, media_type)

    if detected == "text/plain":
        text = data.decode("utf-8")
        return text_to_raw(text, media_type=detected)
    if detected == "application/pdf":
        return pdf_to_raw(data, limits=lim)
    if detected.startswith("image/"):
        return image_to_raw(data, media_type=detected, limits=lim)

    raise ConvertError("unsupported media type")


__all__ = ["ConvertError", "ConvertLimits", "RawDocument", "convert", "render_page_png"]
