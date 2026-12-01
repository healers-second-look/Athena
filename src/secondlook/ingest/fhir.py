"""FHIR R4 Bundle parser — structured events plus text attachments for de-id."""

from __future__ import annotations

import base64
import json
import re
from datetime import date, datetime
from typing import Any

from secondlook.ingest.drafts import (
    GENERATOR_VERSION,
    STRUCTURED_EXTRACTOR,
    FhirParseResult,
    ParseReport,
    TextAttachment,
    check_input_limits,
    try_add_draft,
)
from secondlook.ingest.structured._columns import normalise_header
from secondlook.ingest.structured.labs import (
    _build_analyte_index,
    _match_row_kind,
    _parse_ecog_value,
)
from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

_ANTINEOPLASTIC_HINTS = re.compile(
    r"(chemo|trastuzumab|pertuzumab|pembrolizumab|osimertinib|carboplatin|"
    r"paclitaxel|doxorubicin|cyclophosphamide|bevacizumab|fulvestrant|"
    r"tamoxifen|letrozole|anastrozole|ribociclib|palbociclib|abemaciclib)",
    re.I,
)


def _iso_date_from_fhir(value: str | None) -> str | None:
    if not value or not isinstance(value, str):
        return None
    return value[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", value) else None


def _age_years_from_birth(birth_date: str, reference: date) -> int | None:
    try:
        born = datetime.strptime(birth_date[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    years = reference.year - born.year
    if (reference.month, reference.day) < (born.month, born.day):
        years -= 1
    return max(years, 0)


def _display_text(codeable: dict | None) -> str | None:
    if not isinstance(codeable, dict):
        return None
    text = codeable.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    coding = codeable.get("coding")
    if isinstance(coding, list):
        for item in coding:
            if isinstance(item, dict):
                display = item.get("display")
                if isinstance(display, str) and display.strip():
                    return display.strip()
    return None


def _observation_categories(observation: dict) -> set[str]:
    categories: set[str] = set()
    for cat in observation.get("category") or []:
        display = _display_text(cat)
        if display:
            categories.add(display.lower())
        for coding in cat.get("coding") or []:
            code = coding.get("code")
            if isinstance(code, str):
                categories.add(code.lower())
    return categories


def _parse_bundle_resources(bundle: dict) -> list[dict]:
    entries = bundle.get("entry") or []
    resources: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        resource = entry.get("resource")
        if isinstance(resource, dict):
            resources.append(resource)
    return resources


def _map_performance_observation(
    observation: dict,
    drafts: list,
    skipped: dict[str, int],
    ref: str,
) -> None:
    value_qty = observation.get("valueQuantity") or {}
    value_int = observation.get("valueInteger")
    code_text = _display_text(observation.get("code")) or ""
    combined = code_text.lower()
    scale = ""
    if "ecog" in combined:
        scale = "ECOG"
    elif "karnofsky" in combined or "kps" in combined:
        scale = "KPS"
    if not scale:
        return
    value = value_int if isinstance(value_int, int) else None
    if value is None and isinstance(value_qty.get("value"), (int, float)):
        value = int(value_qty["value"])
    if value is None:
        val_str = _display_text(observation.get("valueCodeableConcept"))
        if scale == "ECOG" and val_str:
            value = _parse_ecog_value(val_str)
    if value is None:
        skipped["performance_unparseable"] = skipped.get("performance_unparseable", 0) + 1
        return
    payload = {"scale": scale, "value": value}
    assessed_on = _iso_date_from_fhir(observation.get("effectiveDateTime"))
    if assessed_on:
        payload["assessed_on"] = assessed_on
    try_add_draft(
        drafts,
        skipped,
        event_type="PERFORMANCE_STATUS",
        payload=payload,
        field_confidences={"scale": 1.0, "value": 1.0},
        evidence_spans={"value": {"ref": ref, "verified": True}},
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
        occurred_at=assessed_on,
    )


def _map_lab_observation(
    observation: dict,
    drafts: list,
    skipped: dict[str, int],
    ref: str,
    analyte_index: dict,
    biomarker_rows: list,
    performance_rows: list,
) -> None:
    code_text = _display_text(observation.get("code")) or ""
    value_qty = observation.get("valueQuantity") or {}
    value = value_qty.get("value")
    unit = value_qty.get("unit") or value_qty.get("code")
    if value is None:
        value = observation.get("valueString")
    if value is None:
        skipped["lab_missing_value"] = skipped.get("lab_missing_value", 0) + 1
        return

    kind = _match_row_kind(code_text, biomarker_rows, performance_rows)
    measured_on = _iso_date_from_fhir(observation.get("effectiveDateTime"))

    if kind == "biomarker":
        name = code_text
        for row in biomarker_rows:
            if any(p in normalise_header(code_text) for p in row.get("patterns", [])):
                name = row["name"]
                break
        payload = {"name": name, "value": value}
        if unit:
            payload["unit"] = str(unit)
        if measured_on:
            payload["measured_on"] = measured_on
        try_add_draft(
            drafts,
            skipped,
            event_type="BIOMARKER_MEASURED",
            payload=payload,
            field_confidences={"name": 1.0, "value": 1.0},
            evidence_spans={"value": {"ref": ref, "verified": True}},
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
            occurred_at=measured_on,
        )
        return

    meta = analyte_index.get(normalise_header(code_text))
    analyte = meta["canonical"] if meta else code_text
    conf = 1.0 if meta else 0.7
    payload: dict[str, Any] = {"analyte": analyte, "value": value}
    if unit:
        payload["unit"] = str(unit)
    if measured_on:
        payload["measured_on"] = measured_on
    if meta and meta.get("panel"):
        payload["panel"] = meta["panel"]
    try_add_draft(
        drafts,
        skipped,
        event_type="LAB_RESULT",
        payload=payload,
        field_confidences={"analyte": conf, "value": 1.0},
        evidence_spans={"analyte": {"ref": ref, "verified": True}},
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
        occurred_at=measured_on,
    )


def _map_genomic_observation(
    observation: dict,
    drafts: list,
    skipped: dict[str, int],
    ref: str,
) -> None:
    components = observation.get("component") or []
    gene = None
    protein = None
    for component in components:
        code_text = (_display_text(component.get("code")) or "").lower()
        val = _display_text(component.get("valueCodeableConcept")) or component.get("valueString")
        if not isinstance(val, str):
            continue
        if "gene" in code_text:
            gene = val
        elif "amino" in code_text or "protein" in code_text or "hgvs" in code_text:
            forms = protein_variant_forms(val)
            protein = forms[2] if len(forms) >= 3 else (forms[1] if len(forms) > 1 else forms[0])
    if not gene or not protein:
        skipped["genomic_incomplete"] = skipped.get("genomic_incomplete", 0) + 1
        return
    payload = {
        "gene": normalize_gene(gene),
        "variant": protein,
        "assay": "NGS (FHIR)",
    }
    try_add_draft(
        drafts,
        skipped,
        event_type="ALTERATION_OBSERVED",
        payload=payload,
        field_confidences={"gene": 1.0, "variant": 1.0, "assay": 1.0},
        evidence_spans={
            "gene": {"ref": ref, "verified": True},
            "variant": {"ref": ref, "verified": True},
        },
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
    )


def _map_condition(
    condition: dict,
    drafts: list,
    skipped: dict[str, int],
    ref: str,
) -> None:
    code_text = _display_text(condition.get("code")) or ""
    if not code_text:
        skipped["condition_missing_text"] = skipped.get("condition_missing_text", 0) + 1
        return
    lower = code_text.lower()
    is_cancer = any(token in lower for token in ("carcinoma", "cancer", "malignant", "neoplasm"))
    stage = condition.get("stage")
    if is_cancer and isinstance(stage, list) and stage:
        assessment = _display_text(stage[0].get("summary") if isinstance(stage[0], dict) else None)
        assessment_words = ("progression", "response", "stable", "progressed")
        if assessment and any(word in assessment.lower() for word in assessment_words):
            assessed_on = _iso_date_from_fhir(condition.get("recordedDate"))
            payload: dict[str, Any] = {"status": assessment}
            if assessed_on:
                payload["assessed_on"] = assessed_on
                payload["modality"] = "clinical"
            try_add_draft(
                drafts,
                skipped,
                event_type="DISEASE_ASSESSMENT",
                payload=payload,
                field_confidences={"status": 1.0},
                evidence_spans={"status": {"ref": ref, "verified": True}},
                extractor=STRUCTURED_EXTRACTOR,
                generator_version=GENERATOR_VERSION,
                occurred_at=assessed_on,
            )
        return
    if is_cancer:
        return
    status = None
    clinical_status = condition.get("clinicalStatus")
    if isinstance(clinical_status, dict):
        status = _display_text(clinical_status)
    payload = {"condition": code_text}
    if status:
        mapped = status.lower()
        if mapped in {"active", "resolved", "history"}:
            payload["status"] = mapped
        elif "active" in mapped:
            payload["status"] = "active"
    noted_on = _iso_date_from_fhir(condition.get("onsetDateTime") or condition.get("recordedDate"))
    if noted_on:
        payload["noted_on"] = noted_on
    try_add_draft(
        drafts,
        skipped,
        event_type="COMORBIDITY",
        payload=payload,
        field_confidences={"condition": 1.0},
        evidence_spans={"condition": {"ref": ref, "verified": True}},
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
        occurred_at=noted_on,
    )


def _treatment_action(resource: dict) -> str | None:
    status = (resource.get("status") or "").lower()
    if status in {"active", "completed", "in-progress", "on-hold"}:
        return "started"
    if status in {"stopped", "cancelled", "entered-in-error", "intended"}:
        return "stopped"
    period = resource.get("effectivePeriod") or resource.get("period") or {}
    if isinstance(period, dict) and period.get("end"):
        return "stopped"
    if isinstance(period, dict) and period.get("start"):
        return "started"
    return "started"


def _map_medication(
    resource: dict,
    drafts: list,
    skipped: dict[str, int],
    ref: str,
    resource_type: str,
) -> None:
    med = resource.get("medicationCodeableConcept") or resource.get("medicationReference") or {}
    if isinstance(resource.get("medicationReference"), dict):
        med = resource.get("medicationCodeableConcept") or {}
    display = _display_text(med) if isinstance(med, dict) else None
    if not display:
        display = resource.get("medicationCodeableConcept", {}).get("text")
    if not isinstance(display, str) or not display.strip():
        skipped["medication_missing_display"] = skipped.get("medication_missing_display", 0) + 1
        return
    if not _ANTINEOPLASTIC_HINTS.search(display):
        key = "medication_not_antineoplastic"
        skipped[key] = skipped.get(key, 0) + 1
        return
    regimen = display.strip().lower()
    action = _treatment_action(resource)
    if action is None:
        skipped["medication_unmapped_action"] = skipped.get("medication_unmapped_action", 0) + 1
        return
    occurred = _iso_date_from_fhir(
        resource.get("effectiveDateTime")
        or (resource.get("effectivePeriod") or {}).get("start")
        or resource.get("authoredOn")
    )
    try_add_draft(
        drafts,
        skipped,
        event_type="TREATMENT_LINE",
        payload={"regimen": regimen, "action": action},
        field_confidences={"regimen": 1.0, "action": 1.0},
        evidence_spans={"regimen": {"ref": f"{resource_type}/{ref}", "verified": True}},
        extractor=STRUCTURED_EXTRACTOR,
        generator_version=GENERATOR_VERSION,
        occurred_at=occurred,
    )


def _map_diagnostic_report(
    resource: dict,
    attachments: list[TextAttachment],
) -> None:
    res_id = resource.get("id", "unknown")
    for form in resource.get("presentedForm") or []:
        if not isinstance(form, dict):
            continue
        if form.get("contentType") == "text/plain" and isinstance(form.get("data"), str):
            try:
                text = base64.b64decode(form["data"]).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                continue
            attachments.append(
                TextAttachment(
                    ref=f"DiagnosticReport/{res_id}/presentedForm",
                    text=text,
                    requires_deidentification=True,
                )
            )
    conclusion = resource.get("conclusion")
    if isinstance(conclusion, str) and conclusion.strip():
        attachments.append(
            TextAttachment(
                ref=f"DiagnosticReport/{res_id}/conclusion",
                text=conclusion.strip(),
                requires_deidentification=True,
            )
        )


def parse_fhir_bundle(
    bundle: dict[str, Any],
    *,
    reference_date: date | None = None,
) -> FhirParseResult:
    """Parse an R4 Bundle JSON document into drafts and text attachments."""
    skipped: dict[str, int] = {}
    warnings: list[str] = []
    drafts: list = []
    attachments: list[TextAttachment] = []
    age_years: int | None = None
    ref_day = reference_date or date.today()

    raw = json.dumps(bundle)
    resources = _parse_bundle_resources(bundle)
    limit_err = check_input_limits(raw, record_count=len(resources))
    if limit_err:
        report = ParseReport(drafts=(), skipped=skipped, warnings=(limit_err,))
        return FhirParseResult(report=report, attachments=(), age_years=None)

    analyte_index, biomarker_rows, performance_rows = _build_analyte_index()

    for resource in resources:
        rtype = resource.get("resourceType")
        rid = resource.get("id", "unknown")
        ref = f"{rtype}/{rid}"
        if rtype == "Patient":
            birth = resource.get("birthDate")
            if isinstance(birth, str):
                age_years = _age_years_from_birth(birth, ref_day)
            continue
        if rtype in {"Practitioner", "Organization", "RelatedPerson", "Coverage"}:
            continue
        if rtype == "Condition":
            _map_condition(resource, drafts, skipped, ref)
        elif rtype == "Observation":
            categories = _observation_categories(resource)
            code_text = (_display_text(resource.get("code")) or "").lower()
            if "vital-signs" in categories or "survey" in categories or "ecog" in code_text:
                _map_performance_observation(resource, drafts, skipped, ref)
            elif resource.get("component"):
                _map_genomic_observation(resource, drafts, skipped, ref)
            elif "laboratory" in categories or "laboratory" in code_text:
                _map_lab_observation(
                    resource,
                    drafts,
                    skipped,
                    ref,
                    analyte_index,
                    biomarker_rows,
                    performance_rows,
                )
            elif any(m in code_text for m in ("her2", "er ", "pr ", "ki-67", "tmb", "msi")):
                _map_lab_observation(
                    resource,
                    drafts,
                    skipped,
                    ref,
                    analyte_index,
                    biomarker_rows,
                    performance_rows,
                )
            else:
                skipped["observation_unmapped"] = skipped.get("observation_unmapped", 0) + 1
        elif rtype in {"MedicationStatement", "MedicationRequest", "MedicationAdministration"}:
            _map_medication(resource, drafts, skipped, rid, rtype)
        elif rtype == "DiagnosticReport":
            _map_diagnostic_report(resource, attachments)
        else:
            skipped["unknown_resource_type"] = skipped.get("unknown_resource_type", 0) + 1

    report = ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=tuple(warnings))
    return FhirParseResult(report=report, attachments=tuple(attachments), age_years=age_years)


__all__ = ["FhirParseResult", "parse_fhir_bundle"]
