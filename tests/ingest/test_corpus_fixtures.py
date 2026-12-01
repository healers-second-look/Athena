"""Synthetic ingest corpus fixtures: gold YAML and de-identification."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.deid import deidentify

_CORPUS = Path(__file__).resolve().parent / "fixtures" / "corpus"


def test_manifest_and_gold_files_parse():
    manifest = yaml.safe_load((_CORPUS / "manifest.yaml").read_text(encoding="utf-8"))
    assert int(manifest["count"]) >= 24
    for doc in manifest["documents"]:
        gold_path = _CORPUS / f"{doc['id']}.yaml"
        gold = yaml.safe_load(gold_path.read_text(encoding="utf-8"))
        # Discharge summaries in this corpus state staging only, so the correct
        # extraction is "no events"; every other document has gold facts.
        if gold["document_type"] == "discharge_summary":
            assert gold.get("gold_events") == []
        else:
            assert gold.get("gold_events")
        assert gold.get("planted_identifiers")


def test_planted_identifiers_absent_after_deidentify():
    misses: list[str] = []
    for yaml_path in sorted(_CORPUS.glob("*.yaml")):
        if yaml_path.name == "manifest.yaml":
            continue
        meta = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        text = (yaml_path.with_suffix(".txt")).read_text(encoding="utf-8")
        ref = date.fromisoformat(meta["reference_date"])
        out = str(deidentify(text_to_raw(text, media_type="text/plain"), reference_date=ref).text)
        folded = out.lower()
        for item in meta["planted_identifiers"]:
            if item["value"].lower() in folded:
                misses.append(f"{meta['id']}: {item['category']}")
    assert not misses, "de-id recall misses: " + ", ".join(misses[:5])
