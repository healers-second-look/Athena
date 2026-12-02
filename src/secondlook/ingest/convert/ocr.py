"""Tesseract TSV OCR — word boxes and confidences."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from secondlook.ingest.convert.errors import ConvertError
from secondlook.ingest.convert.types import Word

_TESSERACT = shutil.which("tesseract")


def require_tesseract() -> str:
    if not _TESSERACT:
        raise ConvertError("OCR unavailable: tesseract not found")
    return _TESSERACT


def ocr_png_bytes(
    png: bytes,
    *,
    timeout_sec: float,
) -> tuple[str, tuple[Word, ...], float | None]:
    """Run tesseract on a PNG; return page text, words, and mean confidence."""
    tess = require_tesseract()
    with tempfile.TemporaryDirectory(prefix="secondlook-ingest-ocr-") as tmp:
        img_path = Path(tmp) / "page.png"
        img_path.write_bytes(png)
        try:
            proc = subprocess.run(
                [tess, str(img_path), "stdout", "--psm", "3", "tsv"],
                capture_output=True,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConvertError("OCR timed out") from exc
        except OSError as exc:
            raise ConvertError("OCR subprocess failed") from exc

        if proc.returncode != 0:
            raise ConvertError("OCR failed")

        return _parse_tsv(proc.stdout.decode("utf-8", errors="replace"))


def _parse_tsv(tsv: str) -> tuple[str, tuple[Word, ...], float | None]:
    lines_out: list[str] = []
    words: list[Word] = []
    confidences: list[float] = []
    char_cursor = 0
    prev_line_num: str | None = None

    for raw_line in tsv.splitlines():
        if not raw_line.strip() or raw_line.startswith("level\t"):
            continue
        parts = raw_line.split("\t")
        if len(parts) < 12:
            continue
        level = parts[0]
        if level != "5":
            continue
        text = parts[11]
        if not text or text.isspace():
            continue
        try:
            conf = float(parts[10])
        except ValueError:
            conf = -1.0
        if conf < 0:
            continue

        # Tesseract numbers lines within a paragraph within a block, so a line
        # is only identified by the (block, paragraph, line) triple.
        line_num = f"{parts[2]}.{parts[3]}.{parts[4]}"
        if prev_line_num is not None and line_num != prev_line_num and lines_out:
            lines_out.append("\n")
            char_cursor += 1
        prev_line_num = line_num

        if lines_out and not lines_out[-1].endswith("\n"):
            lines_out.append(" ")
            char_cursor += 1

        start = char_cursor
        lines_out.append(text)
        char_cursor += len(text)
        end = char_cursor

        try:
            left = float(parts[6])
            top = float(parts[7])
            width = float(parts[8])
            height = float(parts[9])
        except ValueError:
            left = top = width = height = 0.0
        box = (left, top, left + width, top + height)
        words.append(Word(text=text, start=start, end=end, box=box, conf=conf))
        confidences.append(conf)

    page_text = "".join(lines_out)
    mean_conf = sum(confidences) / len(confidences) if confidences else None
    ocr_page_conf = (mean_conf / 100.0) if mean_conf is not None else None
    return page_text, tuple(words), ocr_page_conf
