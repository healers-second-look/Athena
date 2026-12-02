"""Built-in prompts registered at import time."""

from __future__ import annotations

from secondlook.llm.prompts import _agent as _agent  # noqa: F401
from secondlook.llm.prompts import _ingest as _ingest  # noqa: F401
from secondlook.llm.prompts.registry import Prompt, register

_CHAT_SYSTEM = (
    "You are Athena, a clinical evidence synthesis assistant. You ground "
    "every claim in retrieved sources and cite them using bracketed indices "
    "like [1], [2]. Never fabricate citations. When no source exists for a "
    "claim, you state that explicitly."
)

_CITATION_WITH_SOURCES = (
    "\n\nCITATION GUARD: cite a retrieved source for every clinical claim. "
    "If a claim is not supported by the retrieved context, mark it UNSOURCED."
)

_CITATION_WITHOUT_SOURCES = (
    "\n\nCITATION GUARD: nothing was retrieved for this turn. Open the reply "
    "by stating that no sources were available, and do not assert clinical "
    "facts as though they were sourced."
)

_EVIDENCE_GRADER = (
    "\n\nEVIDENCE GRADING: label each cited item with its CIViC evidence level "
    "(A validated, B clinical, C case study, D preclinical, E inferential) and "
    "never present a level C-E item with the confidence of a level A item."
)

_MODE_EXPLORE = (
    "\n\nMODE explore: breadth over certainty. Surface adjacent findings and "
    "name open questions."
)

_MODE_STRICT = (
    "\n\nMODE strict-evidence: only level A/B evidence. Prefer saying the "
    "evidence is insufficient over extrapolating."
)

_MODE_TUMOR_BOARD = (
    "\n\nMODE tumor-board: structure the reply for a multidisciplinary board -- "
    "what is established, what is contested, what to decide next. This mode is "
    "presentational only; it is NOT the formal Board Session Orchestrator "
    "designed in issue #78 and must not be described as clinically governed."
)

_SYNTHESIS_SYSTEM = (
    "You describe documented evidence for a clinical question. "
    "Describe evidence only. Never assert a treatment recommendation. "
    "End every sentence with [ref:<item_id>] using only ids supplied in "
    "the user message. Invent no ids, no claims, and no case data beyond "
    "the question text and the provided item claims."
)

_JSON_OUTPUT_CONTRACT = (
    "Respond with a JSON array only, [] if nothing found, no prose before or "
    "after. Each object must be "
    '{"event_type": "...", "fields": {"<name>": {"value": ..., "confidence": '
    '0.0-1.0}, ...}, "occurred_at": "YYYY-MM-DD" | null}.'
)

_INTAKE_PATHOLOGY = (
    "Extract structured findings from this pathology report. "
    "Identify any of: ALTERATION_OBSERVED (gene, variant, variant_type, "
    "assay, tested_on), BIOMARKER_MEASURED (name, value, unit, "
    "measured_on). Return only fields explicitly stated in the text; "
    "never infer or guess a value that is not written. " + _JSON_OUTPUT_CONTRACT
)

_INTAKE_SEQUENCING = (
    "Extract structured findings from this sequencing/NGS report. "
    "Identify any of: ALTERATION_OBSERVED (gene, variant, variant_type, "
    "assay, tested_on), BIOMARKER_MEASURED (name, value, unit, "
    "measured_on, e.g. TMB/MSI/PD-L1 if reported). Return only fields "
    "explicitly stated in the text; never infer or guess a value that "
    "is not written. " + _JSON_OUTPUT_CONTRACT
)

_INTAKE_CLINICAL_NOTE = (
    "Extract structured findings from this clinical note. Identify any "
    "of: TREATMENT_LINE (regimen, line, action: started|stopped, "
    "reason), DISEASE_ASSESSMENT (status: response|stable|progression, "
    "sites, assessed_on), CLINICAL_QUESTION (text, if the note poses an "
    "open question). Return only fields explicitly stated in the text; "
    "never infer or guess a value that is not written. " + _JSON_OUTPUT_CONTRACT
)


def _register_builtins() -> None:
    register(Prompt(name="chat.system", version=1, text=_CHAT_SYSTEM))
    register(
        Prompt(
            name="chat.plugin.citation_guard.with_sources", version=1, text=_CITATION_WITH_SOURCES
        )
    )
    register(
        Prompt(
            name="chat.plugin.citation_guard.without_sources",
            version=1,
            text=_CITATION_WITHOUT_SOURCES,
        )
    )
    register(Prompt(name="chat.plugin.evidence_grader", version=1, text=_EVIDENCE_GRADER))
    register(Prompt(name="chat.plugin.mode.explore", version=1, text=_MODE_EXPLORE))
    register(Prompt(name="chat.plugin.mode.strict_evidence", version=1, text=_MODE_STRICT))
    register(Prompt(name="chat.plugin.mode.tumor_board", version=1, text=_MODE_TUMOR_BOARD))
    register(Prompt(name="synthesis.system", version=1, text=_SYNTHESIS_SYSTEM))
    register(Prompt(name="intake.pathology", version=1, text=_INTAKE_PATHOLOGY))
    register(Prompt(name="intake.sequencing", version=1, text=_INTAKE_SEQUENCING))
    register(Prompt(name="intake.clinical_note", version=1, text=_INTAKE_CLINICAL_NOTE))


_register_builtins()
