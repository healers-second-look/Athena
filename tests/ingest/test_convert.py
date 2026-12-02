"""Converter unit tests (fixtures generated at test time)."""

from __future__ import annotations

import io
import shutil

import pytest

from secondlook.ingest.convert import convert
from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.render import render_page_png
from secondlook.ingest.convert.types import ConvertLimits


def _minimal_text_pdf(line: str) -> bytes:
    """Hand-written PDF 1.4 with one text line (no reportlab)."""
    text_op = f"BT /F1 12 Tf 50 250 Td ({line}) Tj ET"
    stream = text_op.encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n",
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n",
        (
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        ),
        f"4 0 obj<</Length {len(stream)}>>stream\n".encode() + stream + b"\nendstream\nendobj\n",
        b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n",
    ]
    body = b"".join(objs)
    header = b"%PDF-1.4\n"
    offsets = []
    pos = len(header)
    for obj in objs:
        offsets.append(pos)
        pos += len(obj)
    xref_pos = pos
    xref = [b"xref\n0 6\n", b"0000000000 65535 f \n"]
    for off in offsets:
        xref.append(f"{off:010d} 00000 n \n".encode())
    xref_bytes = b"".join(xref)
    trailer = b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n" + str(xref_pos).encode() + b"\n%%EOF\n"
    return header + body + xref_bytes + trailer


def test_plain_text_offsets():
    data = b"Hello oncology report\nLine two"
    doc = convert(data, media_type="text/plain")
    assert doc.kind == "text"
    p = doc.pages[0]
    assert doc.text[p.start : p.end] == p.text


def test_magic_byte_pdf_not_filename():
    pdf = _minimal_text_pdf("type-by-magic")
    doc = convert(pdf, filename="report.txt")
    assert doc.media_type == "application/pdf"


def test_size_limit():
    with pytest.raises(ConvertError, match="size limit"):
        convert(b"abcd" * 25, limits=ConvertLimits(max_bytes=10))


def test_unsupported_type():
    with pytest.raises(ConvertError):
        convert(bytes(range(256))[:200], media_type=None)


def test_digital_pdf_text_layer():
    pdf = _minimal_text_pdf("ERBB2 amplification noted in pathology specimen.")
    doc = convert(pdf)
    assert "ERBB2" in doc.text
    assert doc.pages[0].source == "text_layer"


def _image_only_pdf() -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("L", (400, 200), color=255)
    draw = ImageDraw.Draw(img)
    draw.text((20, 80), "UHID: 12345", fill=0)
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PDF")
    return img_bytes.getvalue()


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="no tesseract")
@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="no pdftoppm")
def test_image_only_pdf_page_is_ocr():
    doc = convert(_image_only_pdf())
    assert doc.pages[0].source == "ocr"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract missing")
def test_png_image_convert():
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (300, 120), color=(240, 240, 240))
    ImageDraw.Draw(img).text((10, 40), "Ki-67 30%", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = convert(buf.getvalue())
    assert doc.kind == "image"
    assert doc.pages[0].words


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="no pdftoppm")
def test_render_page_png_pdf():
    pdf = _minimal_text_pdf("render-me")
    png = render_page_png(pdf, 1, media_type="application/pdf")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_page_png_rejects_plain_text():
    with pytest.raises(ConvertError):
        render_page_png(b"hello", 1, media_type="text/plain")


def test_tsv_lines_split_across_blocks():
    from secondlook.ingest.convert.ocr import _parse_tsv

    header = "\t".join(
        "level page_num block_num par_num line_num word_num left top width height conf text".split()
    )
    rows = [
        "5\t1\t1\t1\t1\t1\t10\t10\t40\t10\t95\tFirst",
        "5\t1\t2\t1\t1\t1\t10\t40\t40\t10\t95\tSecond",
    ]
    text, words, _ = _parse_tsv("\n".join([header, *rows]))
    assert text == "First\nSecond"
    assert [w.text for w in words] == ["First", "Second"]
