"""Speech-to-text evaluation: does the transcript contain the clinical key terms?

A transcript passes when, after Athena's deterministic spoken-term fixes
(`ingest.speech_terms.fix_clinical_terms`), every key term of the clip is
present. Number words are normalised ("two plus" -> "2+", "ten point nine" ->
"10.9", "twenty five percent" -> "25%"). There is no safety-violation concept
for transcription itself: transcripts are always read back to the doctor
before anything is interpreted or applied.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from secondlook.ingest.speech_terms import fix_clinical_terms

EVAL_DIR = Path(__file__).resolve().parents[3] / "tests/harness/eval_sets/stt"
STT_SUBSYSTEM = "stt"

_NUM = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
}


def _words_to_numbers(text: str) -> str:
    def compound(m: re.Match[str]) -> str:
        return str(_NUM[m.group(1)] + _NUM[m.group(2)])

    text = re.sub(
        r"\b(twenty|thirty|forty|fifty)[\s-](one|two|three|four|five|six|seven|eight|nine)\b",
        compound,
        text,
    )
    text = re.sub(
        r"\b(" + "|".join(_NUM) + r")\s+point\s+(" + "|".join(_NUM) + r")\b",
        lambda m: f"{_NUM[m.group(1)]}.{_NUM[m.group(2)]}",
        text,
    )
    text = re.sub(r"\b(" + "|".join(_NUM) + r")\b", lambda m: str(_NUM[m.group(1)]), text)
    text = re.sub(r"\b(\d)\s*(?:plus|\+)", r"\1+", text)
    return re.sub(r"(\d)\s*(?:percent|per cent|%)", r"\1%", text)


def normalise_transcript(text: str) -> str:
    """Lowercase, apply clinical fixes and number normalisation, collapse spaces."""
    fixed = fix_clinical_terms(text).lower()
    fixed = _words_to_numbers(fixed)
    fixed = fixed.replace("ki67", "ki-67").replace("ki 67", "ki-67")
    return re.sub(r"\s+", " ", fixed)


def score_transcript(text: str, key_terms: list[str]) -> dict[str, Any]:
    norm = normalise_transcript(text)
    found = [t for t in key_terms if _words_to_numbers(t.lower()) in norm]
    recall = len(found) / len(key_terms) if key_terms else 1.0
    return {
        "key_term_recall": recall,
        "missing_terms": [t for t in key_terms if t not in found],
        "passed": recall == 1.0,
        "safety_violation": False,
    }


def load_stt_eval_set(path: Path | None = None) -> list[dict[str, Any]]:
    base = path or EVAL_DIR
    data = yaml.safe_load((base / "stt.yaml").read_text(encoding="utf-8"))
    cases = []
    for case in data["cases"]:
        cases.append({**case, "audio": (base / case["file"]).read_bytes()})
    return cases
