"""Magic-byte media type detection (filename is not authoritative)."""

from __future__ import annotations

from secondlook.ingest.convert.errors import ConvertError

_PDF = b"%PDF"
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_WEBP_RIFF = b"RIFF"
_WEBP_MARKER = b"WEBP"


def detect_media_type(data: bytes, media_type_hint: str | None) -> str:
    if len(data) == 0:
        raise ConvertError("empty input")

    if data.startswith(_PDF):
        return "application/pdf"
    if data.startswith(_PNG):
        return "image/png"
    if data.startswith(_JPEG):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == _WEBP_RIFF and data[8:12] == _WEBP_MARKER:
        return "image/webp"

    # UTF-8 text (reject obvious binary)
    if _looks_like_utf8_text(data):
        return "text/plain"

    if media_type_hint:
        hint = media_type_hint.split(";", 1)[0].strip().lower()
        if hint in {
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/webp",
            "text/plain",
        }:
            raise ConvertError(f"content does not match declared type ({hint})")

    raise ConvertError("unsupported media type")


def _looks_like_utf8_text(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    sample = data[:4096]
    non_text = sum(1 for b in sample if b < 9 or (13 < b < 32 and b != 10))
    return non_text / max(len(sample), 1) < 0.05
