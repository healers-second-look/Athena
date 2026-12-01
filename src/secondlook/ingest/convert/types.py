"""Types for raw converted documents (page text, offsets, OCR word boxes)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PageSource = Literal["text_layer", "ocr"]
DocumentKind = Literal["text", "pdf_digital", "pdf_scanned", "image"]


@dataclass(frozen=True)
class Word:
    """One OCR token with offsets into page text and a bounding box in page pixels."""

    text: str
    start: int
    end: int
    box: tuple[float, float, float, float]
    conf: float


@dataclass(frozen=True)
class Page:
    """One page's extracted text and optional OCR metadata."""

    number: int
    text: str
    start: int
    end: int
    source: PageSource
    ocr_confidence: float | None
    words: tuple[Word, ...]


@dataclass(frozen=True)
class RawDocument:
    """Full document text with per-page slices indexed by character offsets."""

    kind: DocumentKind
    media_type: str
    content_sha256: str
    pages: tuple[Page, ...]
    text: str
    page_image_dpi: int | None

    def __post_init__(self) -> None:
        for page in self.pages:
            if self.text[page.start : page.end] != page.text:
                raise ValueError("page offsets do not match joined document text")


@dataclass(frozen=True)
class ConvertLimits:
    max_bytes: int = 25 * 1024 * 1024
    max_pages: int = 60
    max_image_pixels: int = 178_956_970
    ocr_dpi: int = 300
    subprocess_timeout_sec: float = 120.0
    min_text_layer_chars: int = 25


__all__ = [
    "ConvertLimits",
    "DocumentKind",
    "Page",
    "PageSource",
    "RawDocument",
    "Word",
]
