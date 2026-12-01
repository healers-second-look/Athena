"""De-identification for short free text a doctor types or says (Ask Athena
questions, review instructions) before it is sent to a model or stored."""

from __future__ import annotations

from dataclasses import dataclass

from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import deidentify


@dataclass(frozen=True)
class CleanText:
    text: str
    blocked: bool
    redaction_counts: dict[str, int]


def clean_free_text(text: str) -> CleanText:
    """Run the same local de-identification used for documents. Identifiers are
    replaced by placeholders such as [NAME]; `blocked` means one could not be
    removed with confidence and the text must not be used."""
    result = deidentify(text_to_raw(text, media_type="text/plain"))
    return CleanText(text=str(result.text), blocked=result.blocked, redaction_counts=result.counts)
