# UI Flow — Doctor workspace (`/w/*`)

High-stakes rules (calm defaults, alert hierarchy, provenance, read-back, friction matched to risk) are asserted in `web/src/workspace/highStakes.test.jsx` and reviewed screen-by-screen in `docs/ui-review.md`.

## Alert hierarchy

Four levels everywhere in the workspace: **Info**, **Advisory**, **Caution**, **Warning**. Each level uses a distinct colour token, icon, and text label (`Alert.jsx`, `Toast.jsx`). Caution and Warning never auto-dismiss.

## Copy rules

Banned in UI strings (`web/src/workspace/i18n/locales/en.json`, enforced by `i18n.test.js`):

- recommended treatment, recommend, proven, will work, guaranteed, cure (word boundaries, case-insensitive)
- Also avoided: prescribe, diagnosis:

Required phrasing where clinical judgement is implied:

- **“for physician review”** on sign-in subtitle, Ask caption, Trials intro, and access-pathway search hint.

Use: documented, pending review, computational signal (Tier 2 elsewhere), plausibility.

## Primary flow

```text
Sign in → Patients → New patient → Upload documents → Review queue
  → (compare | edit | accept | reject | bulk structured)
  → Correction bar (voice or typed) → Read-back sheet → Apply
  → Overview + changes → Ask → Trials → Sign out
```

### 1 — Sign in (`/w/sign-in`)

Email + password → session cookie + CSRF token. Idle warning 2 minutes before timeout.

### 2 — Patients (`/w/`)

Searchable case list; open case or create new patient.

### 3 — New patient (panel)

Label, cancer type, optional age/stage; inline validation.

### 4 — Case shell (all tabs)

Fixed **case strip**: patient, cancer/stage, molecular, current line, ECOG, open question, review pills — same order on every tab (`CaseStrip.jsx`).

Tabs: Overview | Review | Timeline | Trials | Ask.

### 5 — Upload (panel from review/overview)

Structured paths (VCF, lab CSV) and documents; blocked ingest surfaces Caution/Warning.

### 6 — Review queue

Proposal cards: provenance chip, verified/unverified, low-confidence fields, conflicts with compare. Accept blocked until source viewed on risky cards; swipe and bulk accept only for verified, non-conflict **structured** rows.

### 7 — Correction

Voice or typed instruction → interpret → **read-back** with per-row checkboxes → Confirm applies plan.

### 8 — Overview

Confirmed projection plus unseen changes; explicit “Mark as seen”.

### 9 — Ask

Question with citations; rail or tab; caption reminds physician review.

### 10 — Trials

Eligibility match list (no per-criterion pass/fail ticks — API returns matched criterion text only). Access pathways in dev graph `harness_check` load as `unreviewed` until curated.

### Legacy routes

`/cases/:id`, `/cases/:id/queue`, `/cases/:id/timeline`, `/findings/:id` **redirect** into `/w/*` (`App.jsx`). `/chat*` and `/study*` unchanged.

## Automated checks

```bash
cd web && npm run test:all    # vitest + build + bundle budget
python validation/e2e_workspace.py   # live API, see env vars in file header
```