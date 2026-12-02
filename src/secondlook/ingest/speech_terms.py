"""Deterministic fixes for clinical terms speech-to-text commonly mishears.

Applied only to transcribed (voice) instructions, before interpretation, and
only in contexts where the intended term is unambiguous — e.g. a performance
score: "EKG was 1" can only mean ECOG here, because ECOG scores are 0–5 and an
ECG/EKG has no single-digit "score". Everything else is left untouched; the
doctor still sees the read-back before anything is applied.
"""

from __future__ import annotations

import re

# Mishearings of "ECOG" observed with Whisper small.en, followed by a 0–5 score.
_ECOG = re.compile(
    r"\b(?:e\.?\s?cog|ee\s?cog|ekg|ecg|e\.?k\.?g\.?|ekad|ecock|eco|ego)"
    r"(?=\s+(?:score\s+)?(?:is|was|of|=|:)?\s*(?:[0-5]|zero|one|two|three|four|five)\b)",
    re.IGNORECASE,
)
# Spoken forms of HER2 ("her two", "her 2", "her-2").
_HER2 = re.compile(r"\bher[\s-]?(?:2|two)\b", re.IGNORECASE)


def fix_clinical_terms(text: str) -> str:
    """Return the transcript with unambiguous clinical mishearings corrected."""
    text = _ECOG.sub("ECOG", text)
    return _HER2.sub("HER2", text)
