# ruff: noqa: E501  (prompt text: long lines are model-facing content)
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

# Version 2 of the review_edit prompt. In the first real run with a local 7B
# model, version 1 (long UUIDs inside nested JSON) led the model to edit the
# wrong fact (PR instead of HER2). Version 2 lists each fact as one short line
# with a short reference (P1, P2, ...) that the caller maps back to the real id,
# and adds explicit rules plus a worked example. The example is synthetic.
_REVIEW_EDIT_V2 = """You help an oncologist correct facts that were extracted from a patient's reports.
You get the doctor's INSTRUCTION and a list of FACTS. Each fact is one line:
  <ref> | <event type> | field=value; field=value ... | editable: <fields>

Return ONE JSON object and nothing else:
{"edits": [{"proposal_id": "<ref>", "field": "<field>", "new_value": <value>}],
 "accept": ["<ref>", ...],
 "reject": ["<ref>", ...],
 "new": [{"event_type": "<type>", "fields": {"<field>": <value>}}],
 "unclear": null or "<the part of the instruction you could not map>"}

Rules:
1. Use ONLY refs from the FACTS list (P1, P2, ...). Never invent a ref.
2. Pick the fact whose event type AND name match what the doctor said: "HER2 is 2+" changes the fact with name=HER2, never ER, PR or Ki-67. "ECOG is 1" refers to PERFORMANCE_STATUS.
3. If the doctor states a value that a fact ALREADY has, that is a confirmation: put that ref in "accept", do not create an edit.
4. If several facts match (e.g. three HER2 results), apply the instruction to every matching fact whose value differs, and accept the ones that already agree.
5. "accept"/"keep"/"confirm" X -> accept. "reject"/"remove"/"discard"/"wrong" X -> reject.
6. Only edit fields listed as editable. Write new_value as a plain value (number or short text), without the field name.
7. Use "new" only when the doctor states a fact that matches no listed fact.
8. Anything you cannot map goes into "unclear" in the doctor's own words. Do not guess.
9. The instruction often has several parts joined by "and" or commas. Handle EVERY part: each part ends up as an edit, an accept, a reject, a new fact, or in "unclear".
10. Do not also accept a fact you edit: the doctor reviews the edit first.

Example (synthetic, for format only — these facts are NOT the patient's):
INSTRUCTION: KRAS is G12D, ECOG was 2 and drop the PET scan
FACTS:
P1 | ALTERATION_OBSERVED | gene=KRAS; variant=G12V | editable: gene, variant, assay
P2 | LAB_RESULT | analyte=creatinine; unit=mg/dL; value=1.1 | editable: analyte, value, unit, flag
P3 | DISEASE_ASSESSMENT | modality=PET-CT; status=stable | editable: status, modality, recist, sites
P4 | PERFORMANCE_STATUS | scale=ECOG; value=2 | editable: scale, value, assessed_on
Output:
{"edits": [{"proposal_id": "P1", "field": "variant", "new_value": "G12D"}], "accept": ["P4"], "reject": ["P3"], "new": [], "unclear": null}
(P4 is accepted because ECOG already is 2; P2 is untouched because the doctor did not mention it.)
Act ONLY on what the INSTRUCTION below says; never copy actions from this example.
"""

register(Prompt(name="ingest.review_edit", version=2, text=_REVIEW_EDIT_V2))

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


# ---------------------------------------------------------------------------
# Version 2 extraction prompts. Version 1 described the contract abstractly and
# local 7B models (BioMistral, Qwen 2.5) misread it in the first real sweep:
# they put the value inside "quote", left out required fields, or invented
# event types. Version 2 adds explicit rules and a complete worked example.
# The example is synthetic and unrelated to any evaluation document.
# ---------------------------------------------------------------------------

_EXTRACT_RULES_V2 = """Rules:
1. Output ONE JSON object and nothing else: {"events": [ ... ]}.
2. Each event: {"event_type": <one of the allowed types>, "occurred_at": "YYYY-MM-DD" or null, "fields": { ... }}.
3. Inside "fields", EVERY field is its own key, and its value is an object with exactly:
   "value" (the clean value), "confidence" (0.0-1.0), "quote" (the shortest exact text from the document that contains the value), "page" (number or null).
4. Fill every REQUIRED field for the event type. If a required field is not in the document, do not emit that event.
5. "quote" must be copied character-for-character from the document. "value" must appear inside "quote".
6. Never output bracketed tokens such as [NAME] or [ID] as values: they are removed identifiers.
7. Use only the event types and field names listed above. Do not invent new event types (no "DIAGNOSIS", "PATIENT", etc.).
8. If there is nothing to extract, output {"events": []}.

Example (synthetic, for format only):
Document excerpt: "Immunohistochemistry (12-01-2024): ER Positive (80%). HER2: 2+ (equivocal). ECOG 1 at review."
Output:
{"events": [
 {"event_type": "BIOMARKER_MEASURED", "occurred_at": "2024-01-12", "fields": {
   "name": {"value": "ER", "confidence": 0.95, "quote": "ER Positive (80%)", "page": 1},
   "value": {"value": "Positive (80%)", "confidence": 0.95, "quote": "ER Positive (80%)", "page": 1}}},
 {"event_type": "BIOMARKER_MEASURED", "occurred_at": "2024-01-12", "fields": {
   "name": {"value": "HER2", "confidence": 0.95, "quote": "HER2: 2+", "page": 1},
   "value": {"value": "2+", "confidence": 0.95, "quote": "HER2: 2+", "page": 1}}},
 {"event_type": "PERFORMANCE_STATUS", "occurred_at": null, "fields": {
   "scale": {"value": "ECOG", "confidence": 0.9, "quote": "ECOG 1", "page": 1},
   "value": {"value": 1, "confidence": 0.9, "quote": "ECOG 1", "page": 1}}}
]}"""

_FIELDS_V2: dict[str, str] = {
    "ALTERATION_OBSERVED": "gene (required, e.g. PIK3CA), variant (required, protein change e.g. p.E542K), variant_type, assay, tested_on (YYYY-MM-DD), vaf (fraction 0-1)",
    "BIOMARKER_MEASURED": "name (required, e.g. ER, PR, HER2, Ki-67, PD-L1, TMB, MSI), value (required, e.g. 'Positive (90%)', '1+', 30), unit, measured_on (YYYY-MM-DD)",
    "LAB_RESULT": "analyte (required, e.g. Haemoglobin, ALT), value (required, number), unit, reference_low, reference_high, flag (low|normal|high|critical), measured_on (YYYY-MM-DD)",
    "TREATMENT_LINE": "regimen (required, drug names), action (required: started|stopped), line (integer), reason (e.g. progression, toxicity)",
    "DISEASE_ASSESSMENT": "status (required: response|stable|progression), modality (CT|PET-CT|MRI|X-ray|USG|bone_scan|clinical|other), recist (CR|PR|SD|PD|NE), lesion_sites (list of sites), assessed_on (YYYY-MM-DD)",
    "PERFORMANCE_STATUS": "scale (required: ECOG|KPS), value (required: integer), assessed_on (YYYY-MM-DD)",
    "COMORBIDITY": "condition (required), status (active|resolved|history), noted_on (YYYY-MM-DD)",
    "CLINICAL_QUESTION": "text (required: the clinical question asked in the document)",
}

_TYPES_BY_DOC_V2: dict[str, tuple[str, ...]] = {
    "pathology": ("BIOMARKER_MEASURED", "ALTERATION_OBSERVED", "CLINICAL_QUESTION"),
    "sequencing": ("ALTERATION_OBSERVED", "BIOMARKER_MEASURED", "CLINICAL_QUESTION"),
    "clinical_note": (
        "TREATMENT_LINE",
        "DISEASE_ASSESSMENT",
        "PERFORMANCE_STATUS",
        "COMORBIDITY",
        "BIOMARKER_MEASURED",
        "LAB_RESULT",
        "CLINICAL_QUESTION",
    ),
    "lab_report": ("LAB_RESULT", "BIOMARKER_MEASURED", "CLINICAL_QUESTION"),
    "imaging_report": ("DISEASE_ASSESSMENT", "CLINICAL_QUESTION"),
    "discharge_summary": (
        "TREATMENT_LINE",
        "DISEASE_ASSESSMENT",
        "PERFORMANCE_STATUS",
        "COMORBIDITY",
        "LAB_RESULT",
        "BIOMARKER_MEASURED",
        "CLINICAL_QUESTION",
    ),
}


def _extract_prompt_v2(document_type: str, *, vision: bool = False) -> str:
    kinds = "\n".join(f"- {t}: {_FIELDS_V2[t]}" for t in _TYPES_BY_DOC_V2[document_type])
    source = (
        "the attached page image(s) of a clinical document (patient identifiers are blacked out)"
        if vision
        else "the de-identified clinical document text"
    )
    page_note = " Give the page number of each quote." if vision else ""
    return (
        f"You extract structured facts from {source}. Document type: "
        f"{document_type.replace('_', ' ')}. Extract only what the document states; "
        f"never infer or add facts.{page_note}\n\n"
        f"Allowed event types and their fields:\n{kinds}\n\n{_EXTRACT_RULES_V2}"
    )


for _doc_type in _TYPES_BY_DOC_V2:
    register(
        Prompt(name=f"ingest.extract.{_doc_type}", version=2, text=_extract_prompt_v2(_doc_type))
    )
    register(
        Prompt(
            name=f"ingest.vision.{_doc_type}",
            version=2,
            text=_extract_prompt_v2(_doc_type, vision=True),
        )
    )
