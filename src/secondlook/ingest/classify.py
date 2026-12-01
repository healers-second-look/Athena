"""Document-type classification from de-identified text (keywords + optional model)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from secondlook.ingest.deid import DeidentifiedText
from secondlook.llm.base import ChatModel
from secondlook.llm.prompts import get_prompt
from secondlook.llm.routing import get_model_for_task
from secondlook.llm.types import GenerationParams, Message
from secondlook.synthesis.llm_client import LLMClientError

DOCUMENT_TYPES: tuple[str, ...] = (
    "pathology",
    "sequencing",
    "clinical_note",
    "lab_report",
    "imaging_report",
    "discharge_summary",
)

ClassificationMethod = Literal["keywords", "model"]

_KEYWORD_CUES: dict[str, tuple[tuple[str, float], ...]] = {
    "pathology": (
        ("histopathology", 3.0),
        ("ihc", 2.5),
        ("gross description", 2.5),
        ("microscopy", 2.0),
        ("h&e", 2.0),
        ("biopsy", 1.5),
        ("specimen", 1.0),
    ),
    "sequencing": (
        ("ngs", 3.0),
        ("variant", 2.0),
        ("vaf", 2.5),
        ("panel", 2.0),
        ("somatic", 1.5),
        ("genomic", 1.5),
        ("molecular", 1.0),
    ),
    "clinical_note": (
        ("clinical history", 2.0),
        ("assessment", 1.5),
        ("plan", 1.0),
        ("chief complaint", 2.0),
        ("examination", 1.0),
    ),
    "lab_report": (
        ("haemoglobin", 2.5),
        ("hemoglobin", 2.5),
        ("reference interval", 2.5),
        ("reference range", 2.0),
        ("analyte", 1.5),
        ("g/dl", 1.5),
        ("lab result", 2.0),
    ),
    "imaging_report": (
        ("impression", 2.5),
        ("recist", 2.5),
        ("suv", 2.0),
        ("pet", 2.0),
        (" ct ", 1.5),
        ("contrast", 1.0),
        ("lesion", 1.0),
    ),
    "discharge_summary": (
        ("discharge summary", 4.0),
        ("date of admission", 2.5),
        ("course in hospital", 2.5),
        ("discharge medications", 2.0),
        ("condition at discharge", 2.0),
    ),
}

_SCORE_THRESHOLD = 2.5
_DEFAULT_LOW_CONFIDENCE = 0.35

_CLASSIFY_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "document_type": {"type": "string", "enum": list(DOCUMENT_TYPES)},
    },
    "required": ["document_type"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Classification:
    document_type: str
    confidence: float
    method: ClassificationMethod


def _keyword_scores(text: str) -> dict[str, float]:
    lowered = f" {text.lower()} "
    scores: dict[str, float] = {name: 0.0 for name in DOCUMENT_TYPES}
    for doc_type, cues in _KEYWORD_CUES.items():
        for cue, weight in cues:
            if cue.startswith(" ") or cue.endswith(" "):
                if cue in lowered:
                    scores[doc_type] += weight
            elif re.search(rf"\b{re.escape(cue)}\b", lowered):
                scores[doc_type] += weight
    return scores


def _keyword_best(scores: dict[str, float]) -> tuple[str, float, bool]:
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    best_type, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    tied = abs(best_score - second_score) < 1e-9 and best_score > 0
    inconclusive = best_score < _SCORE_THRESHOLD or tied
    conf = min(0.95, 0.4 + best_score * 0.1) if best_score > 0 else 0.2
    return best_type, conf, inconclusive


def _parse_classify_response(raw: str) -> str | None:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    doc_type = data.get("document_type")
    if doc_type in DOCUMENT_TYPES:
        return str(doc_type)
    return None


def classify(
    text: DeidentifiedText,
    *,
    model: ChatModel | None = None,
) -> Classification:
    """Classify document type using weighted keywords, with optional model fallback."""
    scores = _keyword_scores(str(text))
    best_type, kw_conf, inconclusive = _keyword_best(scores)

    if not inconclusive:
        return Classification(document_type=best_type, confidence=kw_conf, method="keywords")

    resolved_model = model
    if resolved_model is None:
        try:
            resolved_model = get_model_for_task("intake_extraction")
        except LLMClientError:
            return Classification(
                document_type="clinical_note",
                confidence=_DEFAULT_LOW_CONFIDENCE,
                method="keywords",
            )

    prompt = get_prompt("ingest.classify")
    messages = [
        Message.system(prompt.text),
        Message.user(str(text)[:50000]),
    ]
    params: GenerationParams | None = None
    if resolved_model.capabilities.json_schema:
        params = GenerationParams(response_schema=_CLASSIFY_SCHEMA)

    response = resolved_model.generate(messages, params=params)
    parsed = None
    if response.parsed_json and isinstance(response.parsed_json, dict):
        dt = response.parsed_json.get("document_type")
        if dt in DOCUMENT_TYPES:
            parsed = str(dt)
    if parsed is None:
        parsed = _parse_classify_response(response.text)

    if parsed is None:
        return Classification(document_type=best_type, confidence=kw_conf, method="keywords")

    return Classification(document_type=parsed, confidence=0.75, method="model")


__all__ = ["DOCUMENT_TYPES", "Classification", "classify"]
