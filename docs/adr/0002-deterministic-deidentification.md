# ADR 0002: Local rule-based de-identification

## Status

Accepted (2026-12-01)

## Context

Ingest must strip direct identifiers before any LLM or persistence step. Third-party NER
libraries (Presidio, spaCy models) and model-based redaction offer higher recall on free-text
names but introduce heavy dependencies, opaque model behaviour, and risk of sending raw text
to external services.

Clinical operators also need auditable, deterministic behaviour that matches offline eval
fixtures and can be re-run without GPU infrastructure.

## Decision

Use **local rule-based de-identification** in `secondlook.ingest.deid`:

1. Pattern dictionaries for Indian hospital identifiers (UHID, MRN, phone, Aadhaar, etc.).
2. **Type gate** — downstream extraction accepts only `DeidentifiedText` from `deidentify()`.
3. **Residual scan** after masking; block document if planted categories remain.
4. **Vision masking** using OCR word boxes for sensitive categories before images reach a model.

No NER library or cloud redaction API is in the default path.

## Trade-offs

| Topic | Rule-based choice | NER / model alternative |
|-------|-------------------|-------------------------|
| Recall on unlabeled names | Lower — only labelled patterns and dictionaries | Higher with PERSON entities |
| Auditability | Fully deterministic, versioned rules | Model/version drift |
| Supply chain | Stdlib + small ingest package | Extra ML deps and models |
| Privacy | Raw text never leaves process for de-id | Model redaction may use remote APIs |

## Mitigations

- Expand labelled patterns and hospital-specific dictionaries from eval corpus misses.
- Residual scan fails closed before extraction.
- Identifier leak metrics in `ingest_eval` (prompt text and optional vision re-OCR).
- Clinician review remains authoritative for corrections.

## Revisit criteria

Re-open this ADR if:

1. Offline de-id recall on the committed corpus falls below agreed thresholds after dictionary
   updates, **and**
2. An on-prem NER model (no cloud inference) is available with signed, reviewable weights, **or**
3. Regulatory guidance requires entity-level redaction beyond pattern rules.

Until then, prefer dictionary and residual-test improvements over new dependencies.