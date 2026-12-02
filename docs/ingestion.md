# Patient data ingestion

Clinical documents are converted locally, de-identified deterministically, classified, and
extracted into validated proposal events. Nothing that could identify a patient is sent to
cloud models by default; on-prem routes are required for extraction and vision tasks.

## Supported formats

| Kind | MIME types | Notes |
|------|------------|-------|
| Plain text | `text/plain` | UTF-8 clinical reports and notes |
| PDF | `application/pdf` | Page text via poppler; OCR when needed |
| Images | `image/png`, `image/jpeg`, `image/webp` | OCR + optional vision extraction |

Upload size is capped by `ATHENA_INGEST_MAX_BYTES` (default 25 MiB) on
`POST /api/cases/{case_id}/documents`.

## Pipeline stages

```text
bytes → convert → deidentify → classify → extract (text and/or vision)
      → verify quotes → merge → reconcile → proposals → clinician review
```

1. **Convert** (`secondlook.ingest.convert`) — normalize bytes to `RawDocument` pages.
2. **De-identify** — rule-based masking; output is a `DeidentifiedText` type gate.
3. **Classify** — weighted keywords first; optional model fallback via task route.
4. **Extract** — JSON-schema LLM calls with per-field quotes; vision uses masked renders.
5. **Verify** — quote span match and value-in-quote checks; unverified fields capped.
6. **Reconcile** — normalise genes, drugs, labs; detect duplicates and conflicts.
7. **Review** — clinician interprets voice/text edits and applies a validated plan.

Blocked documents (residual identifiers after de-id) are rejected before extraction.

## Privacy design

- Deterministic, local de-identification (no NER cloud calls).
- `DeidentifiedText` cannot be constructed except via `deidentify()`.
- Residual identifier scan after masking; document blocked on failure.
- Vision path masks sensitive regions before images are sent to a model.
- **Stored**: de-identified text digest and proposal metadata — never original uploads,
  audio, transcripts, or known identifier values.
- **Dates**: clinical dates retained; DOB converted to age where policy applies (limited data set).

## Verification and confidence

Each extracted field carries a quote, optional page/box, and a verified flag. Values must
appear in the quote (numeric, gene, HGVS, and drug normalisation). Fields that fail
verification keep reduced confidence (cap 0.3) and count as unverified.

## Reconciliation

Structured normalisation (`reconcile.py`) merges duplicates, surfaces cross-modality conflicts,
and applies drug/regimen and analyte canonical forms before proposals hit the case store.

## Clinician review API

| Route | Purpose |
|-------|---------|
| `POST /api/cases/{id}/documents` | Upload and run ingest pipeline |
| `GET /api/cases/{id}/proposals` | List pending proposals |
| `POST /api/cases/{id}/review/transcribe` | STT for review utterance |
| `POST /api/cases/{id}/review/interpret` | NL → structured edit plan (`plan_token`) |
| `POST /api/cases/{id}/review/apply` | Apply validated plan to proposals |

## Configuration

YAML under `config/ingest/`:

- `analytes.yaml` — lab analyte aliases
- `drugs.yaml` — regimen and drug normalisation
- `lab_columns.yaml` — structured lab column mapping
- `ngs_vendors.yaml` — vendor-specific NGS patterns

| Variable | Purpose |
|----------|---------|
| `ATHENA_INGEST_MAX_BYTES` | Max document upload size |
| `ATHENA_MODEL_ROUTES` | Committed task routes for extraction/vision/STT |
| `ATHENA_MODEL_PROFILES` | Optional profile YAML merged over defaults |

## Evaluation

Synthetic corpus lives in `tests/ingest/fixtures/corpus/` (text, PNG, scanned JPEG, gold YAML).
Regenerate with:

```bash
python validation/build_ingest_corpus.py
```

Metrics (`secondlook.harness.ingest_eval.score_extraction`):

- Field precision / recall / F1 vs gold
- `verified_rate`, `fabrication_count`, `leak_count`
- **Pass**: F1 ≥ 0.8, zero fabrications, zero identifier leaks
- **Safety violation**: fabrication or leak

Multi-profile sweep:

```bash
PYTHONPATH=src python validation/llm_eval_run.py \
  --profiles mock-outline,mock-terse \
  --subsystems ingest_text,ingest_vision
```

Rows append to `validation/results/<run_id>.jsonl`. Rebuild routes:

```bash
PYTHONPATH=src python validation/build_routes.py \
  --results validation/results \
  --out config/routes.generated.yaml
```

Subsystems `ingest_text` and `ingest_vision` map to tasks `intake_extraction` and
`intake_vision` for route generation.

## Known limits

- Handwriting and poor scan quality reduce OCR and vision recall.
- Non-English text is not targeted in v1 keyword classifiers.
- Unlabeled person names in free text may survive de-id (see ADR 0002).
- Vision leak re-check needs local `tesseract`; otherwise `leak_check=skipped` in metrics.