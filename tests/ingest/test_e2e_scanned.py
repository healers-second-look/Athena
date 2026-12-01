"""End-to-end: scanned image with planted PHI -> convert -> deidentify."""

from __future__ import annotations

import io
import shutil

import pytest

from secondlook.ingest.convert import convert
from secondlook.ingest.deid import deidentify


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="no tesseract")
def test_scanned_report_redacts_planted_identifiers():
    from PIL import Image, ImageDraw

    name = "Priya Sharma"
    uhid = "UHD445566"
    phone = "+91 9876543210"
    canvas = Image.new("RGB", (800, 480), color=(255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    lines = [
        "ACTREC Synthetic Report",
        f"Name: {name}",
        f"UHID: {uhid}",
        f"Ph: {phone}",
        "Biomarker ERBB2 positive",
    ]
    y = 24
    for line in lines:
        draw.text((24, y), line, fill=(0, 0, 0))
        y += 64

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    doc = convert(buf.getvalue())
    result = deidentify(doc)
    out = str(result.text)
    assert name not in out
    assert uhid not in out
    assert phone.replace(" ", "") not in out.replace(" ", "")
    if uhid in doc.text:
        assert uhid not in out
    name_redaction = next(r for r in result.redactions if r.category == "NAME")
    name_map = next(m for m in result.offset_map if m.orig_start == name_redaction.start)
    page = doc.pages[0]
    assert name_map.page_number == 1
    assert name_map.word_indices
    for idx in name_map.word_indices:
        w = page.words[idx]
        assert w.box[2] > w.box[0]
