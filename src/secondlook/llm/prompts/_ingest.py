"""Ingest classification and extraction prompts (de-identified documents)."""

from __future__ import annotations

from secondlook.llm.prompts.registry import Prompt, register

_EXTRACT_JSON = (
    'Return JSON only: {"events": [{"event_type": str, "occurred_at": "YYYY-MM-DD"|null, '
    '"fields": {name: {"value": any, "confidence": 0.0-1.0, "quote": str, "page": int|null}}}]}. '
    "Copy each quote verbatim from the document. Never invent identifiers; bracketed tokens like "
    "[NAME] are redactions, not values. Use only event types and fields listed for this "
    "document type."
)

_REPAIR = (
    "Re-output only valid JSON matching the ingest extraction contract "
    '{"events": [...]} with event_type, optional occurred_at, and fields containing value, '
    "confidence, quote, and optional page. No prose."
)

_CLASSIFY = (
    "Classify the clinical document into exactly one document_type. "
    "Allowed: pathology, sequencing, clinical_note, lab_report, imaging_report, discharge_summary. "
    'Output JSON: {"document_type": "<one of the allowed values>"}.'
)

_TYPE_SPECS: dict[str, str] = {
    "pathology": (
        "Document type: pathology report.\n"
        "Emit ALTERATION_OBSERVED (gene, variant, optional variant_type, assay, tested_on, origin, "
        "vaf), BIOMARKER_MEASURED (name, value, unit, measured_on), and optional CLINICAL_QUESTION "
        "(text)."
    ),
    "sequencing": (
        "Document type: sequencing / NGS report.\n"
        "Emit ALTERATION_OBSERVED (gene, variant, variant_type, assay, tested_on, origin, vaf) "
        "and optional CLINICAL_QUESTION (text)."
    ),
    "clinical_note": (
        "Document type: clinical note.\n"
        "Emit TREATMENT_LINE (regimen, action, line, reason), DISEASE_ASSESSMENT (status, sites, "
        "assessed_on, modality, recist, lesion_sites), PERFORMANCE_STATUS (scale, value, "
        "assessed_on), COMORBIDITY (condition, status, severity, noted_on), BIOMARKER_MEASURED, "
        "LAB_RESULT, CLINICAL_QUESTION (text)."
    ),
    "lab_report": (
        "Document type: laboratory report.\n"
        "Emit LAB_RESULT (analyte, value, unit, reference_low, reference_high, flag, measured_on, "
        "panel) and optional CLINICAL_QUESTION (text)."
    ),
    "imaging_report": (
        "Document type: imaging report (CT, PET, MRI, etc.).\n"
        "Emit DISEASE_ASSESSMENT (status, sites, assessed_on, modality, recist, lesion_sites) and "
        "optional BIOMARKER_MEASURED, CLINICAL_QUESTION (text)."
    ),
    "discharge_summary": (
        "Document type: discharge summary.\n"
        "Emit TREATMENT_LINE, DISEASE_ASSESSMENT, PERFORMANCE_STATUS, COMORBIDITY, LAB_RESULT, "
        "CLINICAL_QUESTION (text) when present."
    ),
}


def _extract_prompt(document_type: str) -> str:
    return f"{_TYPE_SPECS[document_type]}\n\n{_EXTRACT_JSON}"


def _vision_prompt(document_type: str) -> str:
    return (
        f"Extract structured clinical events from the attached masked document page image(s). "
        f"{_TYPE_SPECS[document_type]}\n\n"
        f"{_EXTRACT_JSON} Include the page number for each field when known."
    )


_REVIEW_EDIT = (
    "You help a clinician correct structured clinical proposals during chart review. "
    "You receive JSON with an instruction and proposals (id, event_type, payload, allowed_fields). "
    "No document text is provided — change only what the instruction clearly states. "
    'Return JSON only: {"edits": [{"proposal_id", "field", "new_value", "unit"?}], '
    '"accept": [ids], "reject": [ids], '
    '"new": [{"event_type", "fields": {...}}], "unclear": str|null}. '
    "Use only proposal ids and fields listed. Never invent facts not implied by the instruction."
)

register(Prompt(name="ingest.classify", version=1, text=_CLASSIFY))
register(Prompt(name="ingest.extract.repair", version=1, text=_REPAIR))
_REVIEW_EDIT_REPAIR = (
    "Re-output valid JSON only for the review_edit contract: "
    '{"edits": [{"proposal_id", "field", "new_value", "unit"?}], '
    '"accept": [ids], "reject": [ids], '
    '"new": [{"event_type", "fields": {...}}], "unclear": str|null}. No prose.'
)

register(Prompt(name="ingest.review_edit", version=1, text=_REVIEW_EDIT))
register(Prompt(name="ingest.review_edit.repair", version=1, text=_REVIEW_EDIT_REPAIR))

for _doc_type in (
    "pathology",
    "sequencing",
    "clinical_note",
    "lab_report",
    "imaging_report",
    "discharge_summary",
):
    register(Prompt(name=f"ingest.extract.{_doc_type}", version=1, text=_extract_prompt(_doc_type)))
    register(Prompt(name=f"ingest.vision.{_doc_type}", version=1, text=_vision_prompt(_doc_type)))
