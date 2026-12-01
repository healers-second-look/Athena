"""Lab result tables — CSV and JSON — routed to LAB_RESULT and related event types."""

from __future__ import annotations

import csv
import io
import json
import re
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
from secondlook.ingest.structured._columns import is_identifier_header, normalise_header

_CONFIG_ROOT = Path(__file__).resolve().parents[4] / "config" / "ingest"


def _load_yaml(name: str) -> dict[str, Any]:
    with (_CONFIG_ROOT / name).open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _build_column_roles() -> dict[str, str]:
    raw = _load_yaml("lab_columns.yaml")
    roles: dict[str, set[str]] = {}
    for role, aliases in raw.items():
        roles[role] = {normalise_header(a) for a in aliases}
    return {alias: role for role, aliases in roles.items() for alias in aliases}


def _build_analyte_index() -> tuple[dict[str, dict], list[dict], list[dict]]:
    raw = _load_yaml("analytes.yaml")
    by_alias: dict[str, dict] = {}
    for entry in raw.get("analytes", []):
        canonical = entry["canonical"]
        meta = {
            "canonical": canonical,
            "unit": entry.get("unit"),
            "panel": entry.get("panel"),
            "conversions": entry.get("conversions", []),
        }
        by_alias[normalise_header(canonical)] = meta
        for alias in entry.get("aliases", []):
            by_alias[normalise_header(alias)] = meta
    biomarker_rows = raw.get("biomarker_rows", [])
    performance_rows = raw.get("performance_rows", [])
    return by_alias, biomarker_rows, performance_rows


_RANGE_SPLIT = re.compile(r"\s*[-–]\s*")
_RANGE_UPTO = re.compile(r"^(?:up\s+to|upto)\s+", re.I)
_RANGE_LT = re.compile(r"^<\s*")


def _parse_float(text: str) -> float | None:
    cleaned = text.strip().replace(",", "")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _parse_reference_range(text: str) -> tuple[float | None, float | None]:
    if not text or not text.strip():
        return None, None
    raw = text.strip()
    low_high = _RANGE_SPLIT.split(raw)
    if len(low_high) == 2:
        lo = _parse_float(low_high[0])
        hi = _parse_float(low_high[1])
        return lo, hi
    if _RANGE_UPTO.match(raw):
        hi = _parse_float(_RANGE_UPTO.sub("", raw))
        return None, hi
    if _RANGE_LT.match(raw):
        hi = _parse_float(_RANGE_LT.sub("", raw))
        return None, hi
    unit_suffix = re.search(r"\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\s+(\S+)", raw)
    if unit_suffix:
        parts = _RANGE_SPLIT.split(raw.split(unit_suffix.group(1))[0])
        if len(parts) == 2:
            return _parse_float(parts[0]), _parse_float(parts[1])
    return None, None


def _apply_unit_conversion(value: float, unit: str | None, meta: dict) -> tuple[float, str | None]:
    canonical_unit = meta.get("unit")
    if unit is None or canonical_unit is None:
        return value, unit or canonical_unit
    norm_unit = unit.strip()
    if norm_unit.lower() == canonical_unit.lower():
        return value, canonical_unit
    for conv in meta.get("conversions", []):
        if norm_unit.lower() == conv["from"].lower():
            return value * float(conv["factor"]), conv["to"]
    return value, norm_unit


def _map_flag_explicit(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    token = str(raw).strip().lower()
    if token in {"h", "high", "hh"}:
        return "high"
    if token in {"l", "low", "ll"}:
        return "low"
    if token in {"critical", "panic"}:
        return "critical"
    if token in {"n", "normal"}:
        return "normal"
    return None


def _compute_flag(
    value: float,
    ref_low: float | None,
    ref_high: float | None,
) -> str | None:
    if ref_low is not None and value < ref_low:
        return "low"
    if ref_high is not None and value > ref_high:
        return "high"
    if ref_low is not None or ref_high is not None:
        return "normal"
    return None


def _match_row_kind(
    analyte_text: str,
    biomarker_rows: list[dict],
    performance_rows: list[dict],
) -> str | None:
    norm = normalise_header(analyte_text)
    for row in performance_rows:
        if any(p in norm for p in row.get("patterns", [])):
            return "performance"
    for row in biomarker_rows:
        if any(p in norm for p in row.get("patterns", [])):
            return "biomarker"
    return None


def _parse_ecog_value(text: str) -> int | None:
    match = re.search(r"\b([0-5])\b", text)
    if match:
        return int(match.group(1))
    try:
        val = int(float(text.strip()))
        if 0 <= val <= 5:
            return val
    except ValueError:
        pass
    return None


def _normalise_date(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    raw = text.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            from datetime import datetime

            return datetime.strptime(raw[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    return None


def _row_evidence(row_index: int, field: str) -> dict[str, Any]:
    return {field: {"ref": f"row:{row_index}", "verified": True}}


def _process_lab_row(
    drafts: list,
    skipped: dict[str, int],
    warnings: list[str],
    *,
    row_index: int,
    analyte_raw: str,
    value_raw: str,
    unit_raw: str | None,
    range_raw: str | None,
    flag_raw: str | None,
    date_raw: str | None,
    analyte_index: dict[str, dict],
    biomarker_rows: list[dict],
    performance_rows: list[dict],
) -> None:
    kind = _match_row_kind(analyte_raw, biomarker_rows, performance_rows)
    measured_on = _normalise_date(date_raw)
    ref = f"row:{row_index}"

    if kind == "performance":
        ecog = _parse_ecog_value(value_raw)
        if ecog is None:
            skipped["ecog_unparseable"] = skipped.get("ecog_unparseable", 0) + 1
            return
        payload = {"scale": "ECOG", "value": ecog}
        if measured_on:
            payload["assessed_on"] = measured_on
        try_add_draft(
            drafts,
            skipped,
            event_type="PERFORMANCE_STATUS",
            payload=payload,
            field_confidences={"scale": 1.0, "value": 1.0},
            evidence_spans=_row_evidence(row_index, "value"),
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
            occurred_at=measured_on,
        )
        return

    if kind == "biomarker":
        name = ""
        for row in biomarker_rows:
            if any(p in normalise_header(analyte_raw) for p in row.get("patterns", [])):
                name = row["name"]
                break
        if not name:
            skipped["biomarker_unmapped"] = skipped.get("biomarker_unmapped", 0) + 1
            return
        value: int | float | str
        try:
            value = float(value_raw.strip())
        except ValueError:
            value = value_raw.strip()
        payload = {"name": name, "value": value}
        if unit_raw and unit_raw.strip():
            payload["unit"] = unit_raw.strip()
        if measured_on:
            payload["measured_on"] = measured_on
        try_add_draft(
            drafts,
            skipped,
            event_type="BIOMARKER_MEASURED",
            payload=payload,
            field_confidences={"name": 1.0, "value": 1.0},
            evidence_spans=_row_evidence(row_index, "value"),
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
            occurred_at=measured_on,
        )
        return

    meta = analyte_index.get(normalise_header(analyte_raw))
    conf_analyte = 1.0
    if meta is None:
        meta = {"canonical": analyte_raw.strip(), "unit": None, "panel": None, "conversions": []}
        conf_analyte = 0.7
        warnings.append("unknown_analyte_mapped_raw")
        skipped["unknown_analyte_mapped_raw"] = skipped.get("unknown_analyte_mapped_raw", 0) + 1

    try:
        numeric_value = float(str(value_raw).strip().replace(",", ""))
    except ValueError:
        numeric_value = None
    ref_low, ref_high = _parse_reference_range(range_raw or "")
    unit = unit_raw.strip() if unit_raw else None
    value_out: int | float | str
    field_confidences: dict[str, float] = {"analyte": conf_analyte}
    if numeric_value is not None:
        numeric_value, unit = _apply_unit_conversion(numeric_value, unit, meta)
        value_out = numeric_value
        field_confidences["value"] = 1.0
    else:
        value_out = str(value_raw).strip()
        field_confidences["value"] = 1.0

    flag = _map_flag_explicit(flag_raw)
    flag_confidence = 1.0
    if flag is None and numeric_value is not None:
        flag = _compute_flag(numeric_value, ref_low, ref_high)
        if flag is not None:
            flag_confidence = 0.6

    payload = {"analyte": meta["canonical"], "value": value_out}
    if unit:
        payload["unit"] = unit
        field_confidences["unit"] = 1.0
    if ref_low is not None:
        payload["reference_low"] = ref_low
        field_confidences["reference_low"] = 1.0
    if ref_high is not None:
        payload["reference_high"] = ref_high
        field_confidences["reference_high"] = 1.0
    if flag is not None:
        payload["flag"] = flag
        field_confidences["flag"] = flag_confidence
    if measured_on:
        payload["measured_on"] = measured_on
    if meta.get("panel"):
        payload["panel"] = meta["panel"]
        field_confidences["panel"] = 1.0

    try_add_draft(
        drafts,
        skipped,
        event_type="LAB_RESULT",
        payload=payload,
        field_confidences=field_confidences,
        evidence_spans={"analyte": {"ref": ref, "verified": True}},
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
        occurred_at=measured_on,
    )


def _map_row_columns(
    headers: list[str],
    column_roles: dict[str, str],
) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, header in enumerate(headers):
        if is_identifier_header(header):
            continue
        role = column_roles.get(normalise_header(header))
        if role and role not in mapping:
            mapping[role] = idx
    return mapping


def parse_lab_csv(
    text: str,
) -> ParseReport:
    """Parse a CSV lab export into proposal drafts."""
    drafts: list = []
    skipped: dict[str, int] = {}
    warnings: list[str] = []

    limit_err = check_input_limits(text, record_count=text.count("\n") + 1)
    if limit_err:
        return ParseReport(drafts=(), skipped=skipped, warnings=(limit_err,))

    column_roles = _build_column_roles()
    analyte_index, biomarker_rows, performance_rows = _build_analyte_index()

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    reader = csv.reader(io.StringIO(text), dialect)
    try:
        headers = next(reader)
    except StopIteration:
        return ParseReport(drafts=(), skipped=skipped, warnings=())

    col_map = _map_row_columns(headers, column_roles)
    if "analyte" not in col_map or "value" not in col_map:
        return ParseReport(drafts=(), skipped=skipped, warnings=("missing_required_columns",))

    row_index = 0
    for cells in reader:
        if not cells or all(not c.strip() for c in cells):
            continue
        row_index += 1
        if row_index > 50_000:
            break

        def cell(role: str, row_cells: list[str] = cells) -> str | None:
            idx = col_map.get(role)
            if idx is None or idx >= len(row_cells):
                return None
            return row_cells[idx]

        _process_lab_row(
            drafts,
            skipped,
            warnings,
            row_index=row_index,
            analyte_raw=cell("analyte") or "",
            value_raw=cell("value") or "",
            unit_raw=cell("unit"),
            range_raw=cell("reference_range"),
            flag_raw=cell("flag"),
            date_raw=cell("date"),
            analyte_index=analyte_index,
            biomarker_rows=biomarker_rows,
            performance_rows=performance_rows,
        )

    unique_warnings = tuple(dict.fromkeys(warnings))
    return ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=unique_warnings)


def parse_lab_json(
    payload: list[dict[str, Any]] | dict[str, Any],
) -> ParseReport:
    """Parse a JSON list of lab rows."""
    drafts: list = []
    skipped: dict[str, int] = {}
    warnings: list[str] = []

    rows: list[dict[str, Any]]
    if isinstance(payload, dict):
        rows = payload.get("results") or payload.get("tests") or []
        if not isinstance(rows, list):
            rows = []
    else:
        rows = payload

    raw = json.dumps(payload)
    limit_err = check_input_limits(raw, record_count=len(rows))
    if limit_err:
        return ParseReport(drafts=(), skipped=skipped, warnings=(limit_err,))

    column_roles = _build_column_roles()
    analyte_index, biomarker_rows, performance_rows = _build_analyte_index()

    row_index = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_index += 1
        mapping: dict[str, str | None] = {
            "analyte": None,
            "value": None,
            "unit": None,
            "reference_range": None,
            "flag": None,
            "date": None,
        }
        for key, value in row.items():
            if is_identifier_header(str(key)):
                continue
            role = column_roles.get(normalise_header(str(key)))
            if role and mapping.get(role) is None and value is not None:
                mapping[role] = str(value)
        if not mapping["analyte"] or not mapping["value"]:
            skipped["missing_required_fields"] = skipped.get("missing_required_fields", 0) + 1
            continue
        _process_lab_row(
            drafts,
            skipped,
            warnings,
            row_index=row_index,
            analyte_raw=mapping["analyte"] or "",
            value_raw=mapping["value"] or "",
            unit_raw=mapping["unit"],
            range_raw=mapping["reference_range"],
            flag_raw=mapping["flag"],
            date_raw=mapping["date"],
            analyte_index=analyte_index,
            biomarker_rows=biomarker_rows,
            performance_rows=performance_rows,
        )

    unique_warnings = tuple(dict.fromkeys(warnings))
    return ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=unique_warnings)


__all__ = ["parse_lab_csv", "parse_lab_json"]
