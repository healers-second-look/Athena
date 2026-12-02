"""PDF conversion: text layer per page, OCR for image-only pages."""

from __future__ import annotations

import hashlib
import io

from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.ocr import ocr_png_bytes
from secondlook.ingest.convert.render import render_pdf_page_png
from secondlook.ingest.convert.types import ConvertLimits, Page, PageSource, RawDocument


def _non_ws_count(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def pdf_to_raw(data: bytes, *, limits: ConvertLimits) -> RawDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ConvertError("PDF support unavailable: install ingest extra") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ConvertError("corrupt or unreadable PDF") from exc

    if len(reader.pages) > limits.max_pages:
        raise ConvertError("PDF exceeds page limit")

    pages: list[Page] = []
    full_parts: list[str] = []
    cursor = 0
    any_ocr = False
    all_ocr = True

    for idx, pdf_page in enumerate(reader.pages, start=1):
        try:
            layer_text = pdf_page.extract_text() or ""
        except Exception as exc:
            raise ConvertError("PDF text extraction failed") from exc

        if _non_ws_count(layer_text) >= limits.min_text_layer_chars:
            all_ocr = False
            page_text = layer_text
            source: PageSource = "text_layer"
            words = ()
            ocr_conf = None
        else:
            any_ocr = True
            png = render_pdf_page_png(
                data,
                idx,
                dpi=limits.ocr_dpi,
                timeout_sec=limits.subprocess_timeout_sec,
            )
            page_text, words, ocr_conf = ocr_png_bytes(
                png, timeout_sec=limits.subprocess_timeout_sec
            )
            source = "ocr"

        start = cursor
        full_parts.append(page_text)
        cursor += len(page_text)
        end = cursor

        pages.append(
            Page(
                number=idx,
                text=page_text,
                start=start,
                end=end,
                source=source,
                ocr_confidence=ocr_conf,
                words=words,
            )
        )

        if idx < len(reader.pages):
            full_parts.append("\n\f\n")
            cursor += 3

    full_text = "".join(full_parts)
    kind: RawDocument[kind]
    if all_ocr and pages:
        kind = "pdf_scanned"
    elif any_ocr:
        kind = "pdf_scanned"
    else:
        kind = "pdf_digital"

    digest = hashlib.sha256(data).hexdigest()
    return RawDocument(
        kind=kind,
        media_type="application/pdf",
        content_sha256=digest,
        pages=tuple(pages),
        text=full_text,
        page_image_dpi=limits.ocr_dpi if any_ocr else None,
    )
