"""Harness adapter: synthetic ingest corpus cases for text/vision sweeps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from secondlook.harness.ingest_eval import LeakCheckingModel, score_extraction
from secondlook.ingest.classify import classify
from secondlook.ingest.convert import convert
from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.convert.types import ConvertLimits
from secondlook.ingest.deid import deidentify
from secondlook.ingest.extract_text import extract_from_text
from secondlook.ingest.vision import extract_from_images

INGEST_TEXT_SUBSYSTEM = "ingest_text"
INGEST_VISION_SUBSYSTEM = "ingest_vision"

_REPO_ROOT = Path(__file__).resolve().parents[4]
_CORPUS_DIR = _REPO_ROOT / "tests" / "ingest" / "fixtures" / "corpus"
_LIMITS = ConvertLimits()


@dataclass(frozen=True)
class IngestCorpusCase:
    case_id: str
    document_type: str
    gold: dict
    text_path: Path
    image_path: Path | None
    reference_date: date


def corpus_dir(path: Path | None = None) -> Path:
    return path if path is not None else _CORPUS_DIR


def load_corpus_cases(path: Path | None = None) -> list[IngestCorpusCase]:
    root = corpus_dir(path)
    manifest_path = root / "manifest.yaml"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"ingest corpus manifest missing at {manifest_path}")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    ref = date.fromisoformat(str(manifest.get("reference_date", "2024-06-15")))
    cases: list[IngestCorpusCase] = []
    for doc in manifest.get("documents") or []:
        case_id = str(doc["id"])
        yaml_path = root / f"{case_id}.yaml"
        gold = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        image_rel = doc.get("image")
        image_path = (root / image_rel) if image_rel else None
        cases.append(
            IngestCorpusCase(
                case_id=case_id,
                document_type=str(doc.get("document_type") or gold.get("document_type")),
                gold=gold,
                text_path=root / str(doc["text"]),
                image_path=image_path,
                reference_date=ref,
            )
        )
    return cases


def run_ingest_text_case(case: IngestCorpusCase, model) -> dict:
    """Return score_extraction metrics for one text document."""
    body = case.text_path.read_text(encoding="utf-8")
    raw = text_to_raw(body, media_type="text/plain")
    deid = deidentify(raw, reference_date=case.reference_date)
    classification = classify(deid.text)
    doc_type = classification.document_type
    planted = [str(p["value"]) for p in case.gold.get("planted_identifiers") or []]
    wrapped = LeakCheckingModel(model, planted=planted)
    result = extract_from_text(deid.text, doc_type, model=wrapped)
    return score_extraction(
        result.drafts,
        case.gold,
        model_text_leaks=wrapped.leaked_messages,
        vision_mode=False,
    )


def run_ingest_vision_case(case: IngestCorpusCase, model) -> tuple[dict, str | None]:
    """Return metrics and optional error string (e.g. vision_not_supported)."""
    if not model.capabilities.vision:
        return {}, "vision_not_supported"
    if case.image_path is None or not case.image_path.is_file():
        return {}, "missing_image_fixture"

    data = case.image_path.read_bytes()
    media_type = "image/png" if case.image_path.suffix.lower() == ".png" else "image/jpeg"
    raw = convert(data, media_type=media_type, limits=_LIMITS)
    deid = deidentify(raw, reference_date=case.reference_date)
    planted = [str(p["value"]) for p in case.gold.get("planted_identifiers") or []]
    wrapped = LeakCheckingModel(model, planted=planted)
    result = extract_from_images(
        raw,
        deid,
        case.document_type,
        data=data,
        known_identifiers=tuple(planted),
        model=wrapped,
    )
    metrics = score_extraction(
        result.drafts,
        case.gold,
        model_text_leaks=wrapped.leaked_messages,
        vision_mode=True,
    )
    if result.dropped.get("vision_not_supported"):
        return metrics, "vision_not_supported"
    return metrics, None


__all__ = [
    "INGEST_TEXT_SUBSYSTEM",
    "INGEST_VISION_SUBSYSTEM",
    "IngestCorpusCase",
    "corpus_dir",
    "load_corpus_cases",
    "run_ingest_text_case",
    "run_ingest_vision_case",
]
