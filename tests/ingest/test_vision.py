"""Vision extraction with masking and safety gates."""

from __future__ import annotations

import io
import json
import shutil

import pytest

from secondlook.ingest.convert.types import Page, RawDocument, Word
from secondlook.ingest.deid import deidentify
from secondlook.ingest.extract_text import ExtractionResult
from secondlook.ingest.vision import extract_from_images
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse

_PLANTED = "ZephyrUniqID42"
_HAS_TESS = bool(shutil.which("tesseract"))


def _font():
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(path, 28)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=28)
    except TypeError:
        return ImageFont.load_default()


def _synthetic_png(*, with_phi: bool) -> tuple[bytes, RawDocument]:
    from PIL import Image, ImageDraw

    img = Image.new("L", (800, 400), 255)
    draw = ImageDraw.Draw(img)
    font = _font()
    lines = [
        "NGS Report",
        _PLANTED if with_phi else "redacted-id",
        "EGFR L858R detected",
    ]
    y = 20
    for line in lines:
        draw.text((20, y), line, fill=0, font=font)
        y += 40
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png = buf.getvalue()

    if _HAS_TESS:
        from secondlook.ingest.convert.ocr import ocr_png_bytes

        text, words, _ = ocr_png_bytes(png, timeout_sec=60.0)
    else:
        text = "\n".join(lines) + "\n"
        words = (
            Word(
                text="EGFR",
                start=text.find("EGFR"),
                end=text.find("EGFR") + 4,
                box=(20, 120, 120, 150),
                conf=90.0,
            ),
        )

    page = Page(
        number=1, text=text, start=0, end=len(text), source="ocr", ocr_confidence=90.0, words=words
    )
    raw = RawDocument(
        kind="image",
        media_type="image/png",
        content_sha256="test",
        pages=(page,),
        text=text,
        page_image_dpi=200,
    )
    return png, raw


def _ocr_image_for_planted(png: bytes) -> str:
    from secondlook.ingest.convert.ocr import ocr_png_bytes

    text, _, _ = ocr_png_bytes(png, timeout_sec=60.0)
    return text


@pytest.mark.skipif(not _HAS_TESS, reason="tesseract not available")
def test_masking_hides_planted_identifier_from_model():
    png, raw = _synthetic_png(with_phi=True)
    doc_deid = deidentify(raw, known_identifiers=(_PLANTED,))

    def _script(messages, params, tools):
        for msg in messages:
            assert _PLANTED not in msg.content
            for img in msg.images:
                ocr_text = _ocr_image_for_planted(img.data)
                assert _PLANTED.casefold() not in ocr_text.casefold()
        payload = {
            "events": [
                {
                    "event_type": "ALTERATION_OBSERVED",
                    "occurred_at": None,
                    "fields": {
                        "gene": {
                            "value": "EGFR",
                            "confidence": 0.85,
                            "quote": "EGFR",
                            "page": 1,
                        },
                        "variant": {
                            "value": "L858R",
                            "confidence": 0.85,
                            "quote": "L858R",
                            "page": 1,
                        },
                    },
                }
            ]
        }
        return ModelResponse(text=json.dumps(payload), parsed_json=payload)

    model = FakeChatModel([_script], capabilities=Capabilities(json_schema=True, vision=True))
    result = extract_from_images(
        raw,
        doc_deid,
        "sequencing",
        data=png,
        known_identifiers=(_PLANTED,),
        model=model,
    )
    assert result.dropped.get("masking_failed", 0) == 0
    assert len(result.drafts) >= 1


def test_non_vision_model_counted_not_raised():
    png, raw = _synthetic_png(with_phi=False)
    doc_deid = deidentify(raw)
    model = FakeChatModel([], capabilities=Capabilities(json_schema=True, vision=False))
    result = extract_from_images(
        raw,
        doc_deid,
        "sequencing",
        data=png,
        model=model,
    )
    assert isinstance(result, ExtractionResult)
    assert result.dropped.get("vision_not_supported", 0) >= 1


@pytest.mark.skipif(not _HAS_TESS, reason="tesseract not available")
def test_ocr_low_confidence_page_skipped(monkeypatch):
    png, raw = _synthetic_png(with_phi=False)
    doc_deid = deidentify(raw)

    def _low_conf(png_bytes, *, timeout_sec):
        text = raw.text
        return text, raw.pages[0].words, 0.1

    monkeypatch.setattr(
        "secondlook.ingest.vision.ocr_png_bytes",
        _low_conf,
    )
    model = FakeChatModel(
        [ModelResponse(text='{"events": []}', parsed_json={"events": []})],
        capabilities=Capabilities(json_schema=True, vision=True),
    )
    result = extract_from_images(raw, doc_deid, "sequencing", data=png, model=model)
    assert result.dropped.get("ocr_low_confidence", 0) >= 1
    assert len(model.calls) == 0
