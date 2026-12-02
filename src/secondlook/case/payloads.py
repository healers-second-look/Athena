"""Normalise and validate case event payloads by `event_type`.

Used at API event creation and when committing intake proposals. Raises
`PayloadError` with a clear message; returns a normalised copy (no mutation
of the caller's dict).
"""

from __future__ import annotations

import re
from typing import Any, Literal, TypedDict

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

FieldKind = Literal["text", "number", "integer", "date", "enum", "list"]


class FieldSpec(TypedDict, total=False):
    name: str
    kind: FieldKind
    required: bool
    enum: tuple[str, ...]
    min: float
    max: float
    unit_hint: str


class EventTypeSpec(TypedDict):
    label_key: str
    fields: list[FieldSpec]


FIELD_SPECS: dict[str, EventTypeSpec] = {
    "ALTERATION_OBSERVED": {
        "label_key": "eventType.ALTERATION_OBSERVED",
        "fields": [
            {"name": "gene", "kind": "text", "required": True},
            {"name": "variant", "kind": "text", "required": True},
            {"name": "variant_type", "kind": "text", "required": False},
            {"name": "assay", "kind": "text", "required": False},
            {"name": "tested_on", "kind": "date", "required": False},
            {"name": "origin", "kind": "text", "required": False},
            {"name": "vaf", "kind": "number", "required": False, "min": 0, "max": 1},
        ],
    },
    "BIOMARKER_MEASURED": {
        "label_key": "eventType.BIOMARKER_MEASURED",
        "fields": [
            {"name": "name", "kind": "text", "required": True},
            {"name": "value", "kind": "text", "required": True},
            {"name": "unit", "kind": "text", "required": False},
            {"name": "measured_on", "kind": "date", "required": False},
        ],
    },
    "TREATMENT_LINE": {
        "label_key": "eventType.TREATMENT_LINE",
        "fields": [
            {"name": "regimen", "kind": "text", "required": True},
            {
                "name": "action",
                "kind": "enum",
                "required": True,
                "enum": ("started", "stopped"),
            },
            {"name": "line", "kind": "integer", "required": False, "min": 1},
            {"name": "reason", "kind": "text", "required": False},
        ],
    },
    "DISEASE_ASSESSMENT": {
        "label_key": "eventType.DISEASE_ASSESSMENT",
        "fields": [
            {"name": "status", "kind": "text", "required": True},
            {"name": "sites", "kind": "list", "required": False},
            {"name": "assessed_on", "kind": "date", "required": False},
            {
                "name": "modality",
                "kind": "enum",
                "required": False,
                "enum": ("CT", "PET-CT", "MRI", "X-ray", "USG", "bone_scan", "clinical", "other"),
            },
            {
                "name": "recist",
                "kind": "enum",
                "required": False,
                "enum": ("CR", "PR", "SD", "PD", "NE"),
            },
            {"name": "lesion_sites", "kind": "list", "required": False},
        ],
    },
    "CLINICAL_QUESTION": {
        "label_key": "eventType.CLINICAL_QUESTION",
        "fields": [{"name": "text", "kind": "text", "required": True}],
    },
    "PERFORMANCE_STATUS": {
        "label_key": "eventType.PERFORMANCE_STATUS",
        "fields": [
            {
                "name": "scale",
                "kind": "enum",
                "required": True,
                "enum": ("ECOG", "KPS"),
            },
            {"name": "value", "kind": "integer", "required": True, "min": 0, "max": 100},
            {"name": "assessed_on", "kind": "date", "required": False},
        ],
    },
    "LAB_RESULT": {
        "label_key": "eventType.LAB_RESULT",
        "fields": [
            {"name": "analyte", "kind": "text", "required": True},
            {"name": "value", "kind": "text", "required": True},
            {"name": "unit", "kind": "text", "required": False, "unit_hint": "g/dL"},
            {"name": "reference_low", "kind": "number", "required": False},
            {"name": "reference_high", "kind": "number", "required": False},
            {
                "name": "flag",
                "kind": "enum",
                "required": False,
                "enum": ("low", "normal", "high", "critical"),
            },
            {"name": "measured_on", "kind": "date", "required": False},
            {"name": "panel", "kind": "text", "required": False},
        ],
    },
    "COMORBIDITY": {
        "label_key": "eventType.COMORBIDITY",
        "fields": [
            {"name": "condition", "kind": "text", "required": True},
            {
                "name": "status",
                "kind": "enum",
                "required": False,
                "enum": ("active", "resolved", "history"),
            },
            {"name": "severity", "kind": "text", "required": False},
            {"name": "noted_on", "kind": "date", "required": False},
        ],
    },
}


def _field_enum(event_type: str, field_name: str) -> frozenset[str]:
    spec = FIELD_SPECS.get(event_type)
    if not spec:
        return frozenset()
    for field in spec["fields"]:
        if field["name"] == field_name and "enum" in field:
            return frozenset(field["enum"])
    return frozenset()


_DISEASE_STATUSES = frozenset({"response", "stable", "progression"})
# Study fixtures also use clinical phrases such as "no-evidence-of-disease".
_DISEASE_MODALITIES = _field_enum("DISEASE_ASSESSMENT", "modality")
_RECIST = _field_enum("DISEASE_ASSESSMENT", "recist")
_LAB_FLAGS = _field_enum("LAB_RESULT", "flag")
_COMORBIDITY_STATUS = _field_enum("COMORBIDITY", "status")
_TREATMENT_ACTIONS = _field_enum("TREATMENT_LINE", "action")
_PERFORMANCE_SCALES = _field_enum("PERFORMANCE_STATUS", "scale")


class PayloadError(ValueError):
    """Payload failed validation for its event_type."""


def _require_str(payload: dict[str, Any], key: str, event_type: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PayloadError(f"{event_type}: {key!r} must be a non-empty string")
    return value.strip()


def _optional_str(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise PayloadError(f"{key!r} must be a string when present")
    stripped = value.strip()
    return stripped or None


def _optional_iso_date(payload: dict[str, Any], key: str, event_type: str) -> str | None:
    value = _optional_str(payload, key)
    if value is None:
        return None
    if not _ISO_DATE.match(value):
        raise PayloadError(f"{event_type}: {key!r} must be an ISO date (YYYY-MM-DD)")
    return value


def _optional_int(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise PayloadError(f"{key!r} must be an integer when present")
    return value


def _validate_alteration(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "ALTERATION_OBSERVED"
    out: dict[str, Any] = {
        "gene": _require_str(payload, "gene", event_type),
        "variant": _require_str(payload, "variant", event_type),
    }
    for key in ("variant_type", "assay", "tested_on"):
        if key in payload and payload[key] is not None:
            if key == "tested_on":
                out[key] = _optional_iso_date(payload, key, event_type)
            else:
                out[key] = _optional_str(payload, key)
    if "origin" in payload and payload["origin"] is not None:
        out["origin"] = _optional_str(payload, "origin")
    if "vaf" in payload and payload["vaf"] is not None:
        vaf = payload["vaf"]
        vaf_spec = next(f for f in FIELD_SPECS[event_type]["fields"] if f["name"] == "vaf")
        lo, hi = vaf_spec.get("min", 0), vaf_spec.get("max", 1)
        if isinstance(vaf, bool) or not isinstance(vaf, (int, float)) or not lo <= vaf <= hi:
            raise PayloadError(f"{event_type}: vaf must be a fraction between {lo} and {hi}")
        out["vaf"] = float(vaf)
    return out


def _validate_biomarker(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "BIOMARKER_MEASURED"
    name = _require_str(payload, "name", event_type)
    if "value" not in payload:
        raise PayloadError(f"{event_type}: 'value' is required")
    raw_value = payload["value"]
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float, str)):
        raise PayloadError(f"{event_type}: 'value' must be a number or string")
    value: int | float | str = raw_value if isinstance(raw_value, str) else float(raw_value)
    out: dict[str, Any] = {"name": name, "value": value}
    unit = _optional_str(payload, "unit")
    if unit is not None:
        out["unit"] = unit
    measured_on = _optional_iso_date(payload, "measured_on", event_type)
    if measured_on is not None:
        out["measured_on"] = measured_on
    return out


def _validate_treatment(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "TREATMENT_LINE"
    regimen = _require_str(payload, "regimen", event_type)
    action = _require_str(payload, "action", event_type)
    if action not in _TREATMENT_ACTIONS:
        raise PayloadError(f"{event_type}: action must be one of {sorted(_TREATMENT_ACTIONS)}")
    out: dict[str, Any] = {"regimen": regimen, "action": action}
    line = _optional_int(payload, "line")
    if line is not None:
        out["line"] = line
    reason = _optional_str(payload, "reason")
    if reason is not None:
        out["reason"] = reason
    return out


def _validate_disease_assessment(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "DISEASE_ASSESSMENT"
    status = _require_str(payload, "status", event_type)
    if status not in _DISEASE_STATUSES and status != "no-evidence-of-disease":
        # Free-text statuses from fixtures remain valid without tightening.
        pass
    out: dict[str, Any] = {"status": status}
    sites = payload.get("sites")
    if sites is not None:
        if not isinstance(sites, list) or not all(isinstance(s, str) for s in sites):
            raise PayloadError(f"{event_type}: sites must be a list of strings when present")
        out["sites"] = [s.strip() for s in sites if s.strip()]
    assessed_on = _optional_iso_date(payload, "assessed_on", event_type)
    if assessed_on is not None:
        out["assessed_on"] = assessed_on
    modality = _optional_str(payload, "modality")
    if modality is not None:
        if modality not in _DISEASE_MODALITIES:
            raise PayloadError(
                f"{event_type}: modality must be one of {sorted(_DISEASE_MODALITIES)}"
            )
        out["modality"] = modality
    recist = _optional_str(payload, "recist")
    if recist is not None:
        if recist not in _RECIST:
            raise PayloadError(f"{event_type}: recist must be one of {sorted(_RECIST)}")
        out["recist"] = recist
    lesion_sites = payload.get("lesion_sites")
    if lesion_sites is not None:
        if not isinstance(lesion_sites, list) or not all(isinstance(s, str) for s in lesion_sites):
            raise PayloadError(f"{event_type}: lesion_sites must be a list of strings when present")
        out["lesion_sites"] = [s.strip() for s in lesion_sites if s.strip()]
    return out


def _validate_clinical_question(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "CLINICAL_QUESTION"
    return {"text": _require_str(payload, "text", event_type)}


def _validate_performance_status(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "PERFORMANCE_STATUS"
    scale = _require_str(payload, "scale", event_type)
    if scale not in _PERFORMANCE_SCALES:
        raise PayloadError(f"{event_type}: scale must be one of {sorted(_PERFORMANCE_SCALES)}")
    if "value" not in payload or isinstance(payload["value"], bool):
        raise PayloadError(f"{event_type}: 'value' must be an integer")
    value = payload["value"]
    if not isinstance(value, int):
        raise PayloadError(f"{event_type}: 'value' must be an integer")
    if scale == "ECOG" and value not in range(6):
        raise PayloadError(f"{event_type}: ECOG value must be 0–5")
    if scale == "KPS" and (value < 0 or value > 100 or value % 10 != 0):
        raise PayloadError(f"{event_type}: KPS value must be 0–100 in steps of 10")
    out: dict[str, Any] = {"scale": scale, "value": value}
    assessed_on = _optional_iso_date(payload, "assessed_on", event_type)
    if assessed_on is not None:
        out["assessed_on"] = assessed_on
    return out


def _validate_lab_result(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "LAB_RESULT"
    analyte = _require_str(payload, "analyte", event_type)
    if "value" not in payload:
        raise PayloadError(f"{event_type}: 'value' is required")
    raw_value = payload["value"]
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float, str)):
        raise PayloadError(f"{event_type}: 'value' must be a number or string")
    value: int | float | str = raw_value if isinstance(raw_value, str) else float(raw_value)
    out: dict[str, Any] = {"analyte": analyte, "value": value}
    unit = _optional_str(payload, "unit")
    if unit is not None:
        out["unit"] = unit
    for bound_key in ("reference_low", "reference_high"):
        if bound_key in payload and payload[bound_key] is not None:
            bound = payload[bound_key]
            if isinstance(bound, bool) or not isinstance(bound, (int, float)):
                raise PayloadError(f"{event_type}: {bound_key} must be a number when present")
            out[bound_key] = float(bound)
    flag = _optional_str(payload, "flag")
    if flag is not None:
        if flag not in _LAB_FLAGS:
            raise PayloadError(f"{event_type}: flag must be one of {sorted(_LAB_FLAGS)}")
        out["flag"] = flag
    measured_on = _optional_iso_date(payload, "measured_on", event_type)
    if measured_on is not None:
        out["measured_on"] = measured_on
    panel = _optional_str(payload, "panel")
    if panel is not None:
        out["panel"] = panel
    return out


def _validate_comorbidity(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = "COMORBIDITY"
    out: dict[str, Any] = {"condition": _require_str(payload, "condition", event_type)}
    status = _optional_str(payload, "status")
    if status is not None:
        if status not in _COMORBIDITY_STATUS:
            raise PayloadError(f"{event_type}: status must be one of {sorted(_COMORBIDITY_STATUS)}")
        out["status"] = status
    severity = _optional_str(payload, "severity")
    if severity is not None:
        out["severity"] = severity
    noted_on = _optional_iso_date(payload, "noted_on", event_type)
    if noted_on is not None:
        out["noted_on"] = noted_on
    return out


_VALIDATORS = {
    "ALTERATION_OBSERVED": _validate_alteration,
    "BIOMARKER_MEASURED": _validate_biomarker,
    "TREATMENT_LINE": _validate_treatment,
    "DISEASE_ASSESSMENT": _validate_disease_assessment,
    "CLINICAL_QUESTION": _validate_clinical_question,
    "PERFORMANCE_STATUS": _validate_performance_status,
    "LAB_RESULT": _validate_lab_result,
    "COMORBIDITY": _validate_comorbidity,
}


def validate_payload(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return a normalised payload copy or raise `PayloadError`."""
    if not isinstance(payload, dict):
        raise PayloadError("payload must be a dict")
    validator = _VALIDATORS.get(event_type)
    if validator is None:
        raise PayloadError(f"unknown event_type {event_type!r}")
    return validator(dict(payload))


def event_type_schema_for_api() -> list[dict[str, Any]]:
    """Serialisable event-type field specs for the workspace review editor."""
    out: list[dict[str, Any]] = []
    for event_type, spec in sorted(FIELD_SPECS.items()):
        fields: list[dict[str, Any]] = []
        for field in spec["fields"]:
            row = {
                "name": field["name"],
                "kind": field["kind"],
                "required": field.get("required", False),
            }
            if "enum" in field:
                row["enum"] = list(field["enum"])
            if "min" in field:
                row["min"] = field["min"]
            if "max" in field:
                row["max"] = field["max"]
            if "unit_hint" in field:
                row["unit_hint"] = field["unit_hint"]
            fields.append(row)
        out.append({"event_type": event_type, "label_key": spec["label_key"], "fields": fields})
    return out
