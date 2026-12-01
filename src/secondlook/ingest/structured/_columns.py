"""Column header classification for lab tables (PHI vs clinical fields)."""

from __future__ import annotations

_IDENTIFIER_HEADERS = frozenset(
    {
        "name",
        "patient",
        "patient name",
        "patient id",
        "uhid",
        "mrn",
        "mobile",
        "address",
        "dob",
        "date of birth",
        "id",
    }
)


def is_identifier_header(header: str) -> bool:
    """True when a column must never be read into payloads (potential identifiers)."""
    cleaned = normalise_header(header)
    if not cleaned:
        return False
    if cleaned in _IDENTIFIER_HEADERS:
        return True
    if cleaned.startswith("patient "):
        return True
    return False


def normalise_header(header: str) -> str:
    return " ".join(header.strip().lower().split())
