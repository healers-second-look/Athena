"""Render PDF pages to PNG (poppler) and normalise raster images."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from secondlook.ingest.convert.errors import ConvertError

_PDFTOPPM = shutil.which("pdftoppm")


def require_pdftoppm() -> str:
    if not _PDFTOPPM:
        raise ConvertError("OCR unavailable: pdftoppm not found")
    return _PDFTOPPM


def render_pdf_page_png(
    pdf_bytes: bytes,
    page_number: int,
    *,
    dpi: int,
    timeout_sec: float,
) -> bytes:
    """Render one PDF page to PNG via pdftoppm."""
    if page_number < 1:
        raise ConvertError("invalid page number")
    pdftoppm = require_pdftoppm()
    with tempfile.TemporaryDirectory(prefix="secondlook-ingest-pdf-") as tmp:
        pdf_path = Path(tmp) / "input.pdf"
        pdf_path.write_bytes(pdf_bytes)
        out_prefix = Path(tmp) / "page"
        try:
            proc = subprocess.run(
                [
                    pdftoppm,
                    "-r",
                    str(dpi),
                    "-f",
                    str(page_number),
                    "-l",
                    str(page_number),
                    "-png",
                    str(pdf_path),
                    str(out_prefix),
                ],
                capture_output=True,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConvertError("page render timed out") from exc
        except OSError as exc:
            raise ConvertError("page render failed") from exc

        if proc.returncode != 0:
            raise ConvertError("page render failed")

        candidates = sorted(Path(tmp).glob("page-*.png"))
        if not candidates:
            raise ConvertError("page render produced no image")
        return candidates[0].read_bytes()


def normalise_image_png(image_bytes: bytes, *, max_pixels: int) -> bytes:
    """Apply EXIF orientation, grayscale, return PNG bytes."""
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ConvertError("image support unavailable: install ingest extra") from exc

    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            im = ImageOps.exif_transpose(im)
            pixels = im.width * im.height
            if pixels > max_pixels:
                raise ConvertError("image exceeds pixel limit")
            im = im.convert("L")
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            return buf.getvalue()
    except ConvertError:
        raise
    except OSError as exc:
        raise ConvertError("corrupt or unsupported image") from exc


def render_page_png(
    data: bytes,
    page_number: int,
    *,
    media_type: str,
    dpi: int = 200,
    timeout_sec: float = 120.0,
    max_image_pixels: int = 178_956_970,
) -> bytes:
    """Public helper for vision extraction: PDF page render or normalised image."""
    if media_type == "application/pdf":
        return render_pdf_page_png(data, page_number, dpi=dpi, timeout_sec=timeout_sec)
    if media_type.startswith("image/"):
        if page_number != 1:
            raise ConvertError("image inputs have only one page")
        return normalise_image_png(data, max_pixels=max_image_pixels)
    raise ConvertError("unsupported media type for render")
