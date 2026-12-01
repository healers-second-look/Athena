"""De-identification recall / clinical preservation on synthetic fixtures."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import DeidentifiedText, deidentify

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "deid"


def _load_cases():
    for yaml_path in sorted(_FIXTURES.glob("*.yaml")):
        if yaml_path.name == "manifest.yaml":
            continue
        meta = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        text_path = yaml_path.with_suffix(".txt")
        yield meta, text_path.read_text(encoding="utf-8")


def test_identifier_recall_on_fixtures():
    misses: list[str] = []
    for meta, text in _load_cases():
        ref = date.fromisoformat(meta["reference_date"])
        doc = text_to_raw(text, media_type="text/plain")
        result = deidentify(doc, reference_date=ref)
        out = str(result.text).lower()
        for item in meta["planted_identifiers"]:
            val = item["value"]
            if val.lower() in out:
                misses.append(f"{meta['id']}: {item['category']}")
    assert not misses, "recall misses: " + ", ".join(misses[:10])


def test_clinical_preservation_on_fixtures():
    misses: list[str] = []
    for meta, text in _load_cases():
        ref = date.fromisoformat(meta["reference_date"])
        doc = text_to_raw(text, media_type="text/plain")
        result = deidentify(doc, reference_date=ref)
        out = str(result.text)
        for clinical in meta["clinical_strings"]:
            if clinical not in out:
                misses.append(f"{meta['id']}: {clinical!r}")
    assert not misses, "clinical misses: " + ", ".join(misses[:10])


def test_deidentified_text_cannot_be_constructed_directly():
    try:
        DeidentifiedText(  # type: ignore[call-arg]
            "x", deid_version="deid-1", page_offsets=(), _sentinel=None
        )
    except TypeError:
        return
    raise AssertionError("expected TypeError")
