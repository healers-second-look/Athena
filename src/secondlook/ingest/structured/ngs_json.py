"""NGS vendor JSON reports mapped to genomic proposal drafts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from secondlook.ingest.drafts import (
    GENERATOR_VERSION,
    STRUCTURED_EXTRACTOR,
    ParseReport,
    check_input_limits,
    try_add_draft,
)
from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

_CONFIG_PATH = Path(__file__).resolve().parents[4] / "config" / "ingest" / "ngs_vendors.yaml"


def _load_vendor_config() -> dict[str, Any]:
    with _CONFIG_PATH.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _get_path(data: Any, path: str) -> Any:
    if not path:
        return data
    current = data
    for part in path.split("."):
        if part.endswith("[]"):
            key = part[:-2]
            if not isinstance(current, dict):
                return None
            current = current.get(key)
            return current
        if not isinstance(current, dict):
            return None
        current = current.get(part)
        if current is None:
            return None
    return current


def _pick_variant_string(item: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _variant_payload(
    gene: str,
    protein: str | None,
    variant_type: str | None,
    vaf: float | None,
    ref: str,
) -> tuple[dict, dict[str, float], dict]:
    if not protein:
        return {}, {}, {}
    forms = protein_variant_forms(protein)
    variant = forms[2] if len(forms) >= 3 else (forms[1] if len(forms) > 1 else forms[0])
    payload: dict[str, Any] = {
        "gene": normalize_gene(gene),
        "variant": variant,
        "assay": "NGS (JSON)",
    }
    if variant_type:
        payload["variant_type"] = variant_type
    confidences = {"gene": 1.0, "variant": 1.0, "assay": 1.0}
    evidence = {
        "gene": {"ref": ref, "verified": True},
        "variant": {"ref": ref, "verified": True},
    }
    if variant_type:
        confidences["variant_type"] = 1.0
    if vaf is not None:
        payload["vaf"] = vaf
        confidences["vaf"] = 1.0
        evidence["vaf"] = {"ref": ref, "verified": True}
    return payload, confidences, evidence


def _parse_generic(doc: dict, skipped: dict[str, int]) -> list:
    drafts: list = []
    variants = doc.get("variants") or []
    for idx, item in enumerate(variants):
        if not isinstance(item, dict):
            continue
        gene = item.get("gene")
        if not isinstance(gene, str):
            skipped["variant_missing_gene"] = skipped.get("variant_missing_gene", 0) + 1
            continue
        protein = _pick_variant_string(item, ("protein_change", "hgvs_p", "hgvsP"))
        vaf_raw = item.get("vaf")
        vaf = float(vaf_raw) if isinstance(vaf_raw, (int, float)) else None
        if isinstance(vaf, float) and vaf > 1:
            vaf = vaf / 100.0
        vtype = item.get("variant_type")
        payload, conf, evidence = _variant_payload(
            gene, protein, str(vtype) if vtype else None, vaf, f"variants[{idx}]"
        )
        if not payload:
            skipped["no_protein_annotation"] = skipped.get("no_protein_annotation", 0) + 1
            continue
        try_add_draft(
            drafts,
            skipped,
            event_type="ALTERATION_OBSERVED",
            payload=payload,
            field_confidences=conf,
            evidence_spans=evidence,
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
        )

    for idx, item in enumerate(doc.get("biomarkers") or []):
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not name:
            continue
        value = item.get("value")
        if value is None:
            continue
        payload = {"name": str(name), "value": value}
        unit = item.get("unit")
        if unit:
            payload["unit"] = str(unit)
        try_add_draft(
            drafts,
            skipped,
            event_type="BIOMARKER_MEASURED",
            payload=payload,
            field_confidences={"name": 1.0, "value": 1.0},
            evidence_spans={"value": {"ref": f"biomarkers[{idx}]", "verified": True}},
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
        )

    tmb = doc.get("tmb")
    if tmb is not None:
        try_add_draft(
            drafts,
            skipped,
            event_type="BIOMARKER_MEASURED",
            payload={"name": "TMB", "value": float(tmb), "unit": "mut/Mb"},
            field_confidences={"name": 1.0, "value": 1.0, "unit": 1.0},
            evidence_spans={"value": {"ref": "tmb", "verified": True}},
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
        )

    msi = doc.get("msi")
    if isinstance(msi, str) and msi.strip():
        try_add_draft(
            drafts,
            skipped,
            event_type="BIOMARKER_MEASURED",
            payload={"name": "MSI", "value": msi.strip()},
            field_confidences={"name": 1.0, "value": 1.0},
            evidence_spans={"value": {"ref": "msi", "verified": True}},
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
        )
    return drafts


def _parse_path_map(
    doc: dict,
    vendor: dict,
    skipped: dict[str, int],
) -> list:
    drafts: list = []
    root_path = vendor.get("root", "")
    root = _get_path(doc, root_path) if root_path else doc
    if root is None:
        return drafts
    mappings = vendor.get("mappings", {})
    variant_block = mappings.get("variants", {})
    variant_list = _get_path(root, variant_block.get("path", "")) or []
    fields = variant_block.get("fields", {})
    if isinstance(variant_list, list):
        for idx, item in enumerate(variant_list):
            if not isinstance(item, dict):
                continue
            gene = item.get(fields.get("gene", "gene"))
            protein = item.get(fields.get("protein_change", "protein_change"))
            vtype = item.get(fields.get("variant_type", "variant_type"))
            vaf_raw = item.get(fields.get("vaf", "vaf"))
            vaf = float(vaf_raw) if isinstance(vaf_raw, (int, float)) else None
            if isinstance(vaf, float) and vaf > 1:
                vaf = vaf / 100.0
            if not isinstance(gene, str):
                continue
            payload, conf, evidence = _variant_payload(
                gene,
                str(protein) if protein else None,
                str(vtype) if vtype else None,
                vaf,
                f"{variant_block.get('path')}[{idx}]",
            )
            if not payload:
                skipped["no_protein_annotation"] = skipped.get("no_protein_annotation", 0) + 1
                continue
            try_add_draft(
                drafts,
                skipped,
                event_type="ALTERATION_OBSERVED",
                payload=payload,
                field_confidences=conf,
                evidence_spans=evidence,
                extractor=STRUCTURED_EXTRACTOR,
                generator_version=GENERATOR_VERSION,
            )

    biomarker_block = mappings.get("biomarkers", {})
    biomarker_list = _get_path(root, biomarker_block.get("path", "")) or []
    b_fields = biomarker_block.get("fields", {})
    if isinstance(biomarker_list, list):
        for idx, item in enumerate(biomarker_list):
            if not isinstance(item, dict):
                continue
            name = item.get(b_fields.get("name", "name"))
            value = item.get(b_fields.get("value", "value"))
            if name is None or value is None:
                continue
            payload = {"name": str(name), "value": value}
            unit = item.get(b_fields.get("unit", "unit"))
            if unit:
                payload["unit"] = str(unit)
            try_add_draft(
                drafts,
                skipped,
                event_type="BIOMARKER_MEASURED",
                payload=payload,
                field_confidences={"name": 1.0, "value": 1.0},
                evidence_spans={
                    "value": {"ref": f"{biomarker_block.get('path')}[{idx}]", "verified": True}
                },
                extractor=STRUCTURED_EXTRACTOR,
                generator_version=GENERATOR_VERSION,
            )

    tmb_path = mappings.get("tmb")
    if tmb_path:
        tmb_val = _get_path(root, tmb_path)
        if isinstance(tmb_val, (int, float)):
            unit_path = mappings.get("tmb_unit")
            unit = "mut/Mb"
            if unit_path:
                resolved = _get_path(root, unit_path)
                if isinstance(resolved, str):
                    unit = resolved
            try_add_draft(
                drafts,
                skipped,
                event_type="BIOMARKER_MEASURED",
                payload={"name": "TMB", "value": float(tmb_val), "unit": unit},
                field_confidences={"name": 1.0, "value": 1.0, "unit": 1.0},
                evidence_spans={"value": {"ref": str(tmb_path), "verified": True}},
                extractor=STRUCTURED_EXTRACTOR,
                generator_version=GENERATOR_VERSION,
            )

    msi_path = mappings.get("msi")
    if msi_path:
        msi_val = _get_path(root, msi_path)
        if isinstance(msi_val, str) and msi_val.strip():
            try_add_draft(
                drafts,
                skipped,
                event_type="BIOMARKER_MEASURED",
                payload={"name": "MSI", "value": msi_val.strip()},
                field_confidences={"name": 1.0, "value": 1.0},
                evidence_spans={"value": {"ref": str(msi_path), "verified": True}},
                extractor=STRUCTURED_EXTRACTOR,
                generator_version=GENERATOR_VERSION,
            )
    return drafts


def _detect_vendor(doc: dict, config: dict) -> str | None:
    vendor_id = doc.get("vendor_id") or doc.get("vendor") or doc.get("reportVendor")
    if isinstance(vendor_id, str):
        if vendor_id in config.get("vendors", {}):
            return vendor_id
    if "somaticVariants" in json.dumps(doc):
        return "syntheticsoma"
    if isinstance(doc.get("molecularResults"), dict):
        return "genomewave"
    if "variants" in doc and isinstance(doc["variants"], list):
        return "generic"
    return None


def parse_ngs_json(
    doc: dict[str, Any],
    *,
    vendor: str | None = None,
) -> ParseReport:
    """Parse an NGS JSON report; unknown vendors fail closed with zero drafts."""
    skipped: dict[str, int] = {}
    warnings: list[str] = []
    raw = json.dumps(doc)
    limit_err = check_input_limits(raw, record_count=len(doc.keys()))
    if limit_err:
        return ParseReport(drafts=(), skipped=skipped, warnings=(limit_err,))

    config = _load_vendor_config()
    vendor_key = vendor or _detect_vendor(doc, config)
    if vendor_key is None:
        return ParseReport(drafts=(), skipped=skipped, warnings=("unknown_vendor",))

    drafts: list = []
    if vendor_key == "generic" or config.get("generic", {}).get("vendor_id") == vendor_key:
        drafts = _parse_generic(doc, skipped)
    elif vendor_key in config.get("vendors", {}):
        drafts = _parse_path_map(doc, config["vendors"][vendor_key], skipped)
    else:
        return ParseReport(drafts=(), skipped=skipped, warnings=("unknown_vendor",))

    return ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=tuple(warnings))


__all__ = ["parse_ngs_json"]
