"""Stored review page images must not leak planted identifiers."""

from __future__ import annotations

import shutil
import uuid

import pytest

from secondlook.ingest.page_images import persist_review_page_images

_PLANTED = "ZephyrStoreID88"
_HAS_TESS = bool(shutil.which("tesseract"))


def _synthetic_png(*, with_phi: bool) -> tuple[bytes, object]:
    from PIL import Image, ImageDraw

    img = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(img)
    lines = [
        "Report",
        _PLANTED if with_phi else "safe-token",
        "EGFR detected",
    ]
    y = 20
    for line in lines:
        draw.text((20, y), line, fill=0)
        y += 40
    from io import BytesIO

    buf = BytesIO()
    img.save(buf, format="PNG")
    from secondlook.ingest.convert.types import Page, RawDocument

    raw = RawDocument(
        kind="image",
        media_type="image/png",
        content_sha256="x",
        pages=(
            Page(
                number=1,
                text="x",
                start=0,
                end=1,
                source="ocr",
                ocr_confidence=None,
                words=(),
            ),
        ),
        text="x",
        page_image_dpi=150,
    )
    return buf.getvalue(), raw


@pytest.mark.skipif(not _HAS_TESS, reason="tesseract required")
@pytest.mark.integration
def test_stored_page_images_hide_planted_id():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from secondlook.case.models import Base, SourceDocumentPage
    from secondlook.ingest.convert.ocr import ocr_png_bytes

    engine = create_engine("postgresql+psycopg://athena:athena@localhost:5433/athena")
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        data, raw = _synthetic_png(with_phi=True)
        doc_id = uuid.uuid4()
        refusals = persist_review_page_images(
            session,
            doc_id,
            data=data,
            raw=raw,
            known_identifiers=(_PLANTED,),
        )
        pages = session.query(SourceDocumentPage).filter_by(document_id=doc_id).all()
        assert pages or refusals
        for row in pages:
            text, _, _ = ocr_png_bytes(row.image, timeout_sec=60.0)
            assert _PLANTED.casefold() not in text.casefold()
