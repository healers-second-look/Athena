# Doctor workspace — heuristic review (11 high-stakes rules)

Review date: 2026-12-02. Screens under `/w/*`. Rules reference `docs/ui-flow.md`.

Legend: **Met** = implemented with automated or manual evidence; **Gap** = follow-up.

## Sign-in (`SignInScreen.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 1 Calm by default | Muted layout, single form, no motion on load | — |
| 2 Alert hierarchy | `Alert` levels on errors (`auth.test.jsx`) | — |
| 3 Case strip | N/A | — |
| 4 Provenance | N/A | — |
| 5 Read-back | N/A | — |
| 6 Error prevention | Inline field labels, password toggle | No CAPTCHA (rate limit only server-side) |
| 7 Friction/risk | Sign-in is low risk | — |
| 8 Stable layout | Errors stay until dismissed | — |
| 9 System state | Network error copy; lockout messages | No per-request spinner on submit (button disables only) |
| 10 Simple first | One primary action: Sign in | — |
| 11 Motion | Theme + reduced motion tokens | — |

## Session expiry (`SessionExpiredScreen.jsx`, `AuthProvider.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 9 | Idle warning dialog at 120s (`sessionIdleWarning.test.jsx`); `/w/session-expired` route | Absolute max session not surfaced in UI copy |

## Patients (`PatientsScreen.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 1 | List-first, no dashboard chrome | — |
| 2 | List errors use `Alert` with mapped level | — |
| 6 | Search is plain text | — |
| 9 | Offline banner via `connectionStore` in shell | Reconnect state not E2E-tested |
| 10 | Primary: open case / new patient | — |

## New patient (`NewPatientPanel.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 6 | Age 0–120 enforced (`screens.test.jsx`); required cancer type | DOID optional with little guidance |
| 7 | Create is reversible (case can be abandoned) | No explicit “discard draft” |
| 10 | One primary Create action | — |

## Case strip (all case tabs — `CaseStrip.jsx`, `CaseWorkspace.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 3 | Fixed columns patient → cancer → molecular → line → ECOG → question → review pills (`highStakes.test.jsx`) | Compact phone mode hides columns until expanded (by design) |
| 4 | Pending/conflict pills link to review | Projection fields show “Not recorded” placeholders, not full provenance |

## Overview (`OverviewTab.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 4 | Accepted record vs pending changes separated | Tier 2 not in workspace overview |
| 8 | “Mark as seen” is explicit; changes list persists | — |
| 10 | One primary “Mark as seen” when unseen changes | — |

## Review queue (`ReviewTab.jsx`, `ProposalCard.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 4 | Verified / unverified chips; provenance chip | Model output styling relies on chips, not full column layout |
| 7 | Swipe/bulk gated (`highStakes.test.jsx`, `reviewUtils.js`); source viewed for risky accept | Conflict compare still allows reject without viewing both sources (intentional low friction for reject) |
| 8 | Delayed commit + undo toast | Card hides on schedule (returns on undo) |
| 9 | Upload refresh event | Long ingest lacks per-document progress in strip |

## Compare (`ConflictComparePanel.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 7 | Opens from conflict cards only | No second-step confirm on pick-winner (doctor must confirm via accept path) |
| 10 | Side-by-side, primary actions on cards below | — |

## Edit proposal (`EditProposalPanel.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 6 | Schema-driven fields, validation errors | Free-text fields lack plausibility ranges beyond schema |

## Upload (`UploadPanel.jsx`, `CaseUploadContext.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 2 | Blocked ingest uses Warning/Caution alerts | — |
| 6 | File type/size from API | Duplicate upload feedback could be clearer |

## Source viewer (`SourceViewer.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 4 | Highlights evidence spans | PDF page rendering depends on convert pipeline |

## Correction + read-back (`CorrectionFlow.jsx`, `ReadBackSheet.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 5 | Read-back before `applyReviewPlan` (`highStakes.test.jsx`, `readback.test.jsx`) | Voice path transcript step adds an extra screen (documented) |
| 7 | Checkbox selection on plan rows | — |

## Ask (`AskPanel.jsx`, `AskTab.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 4 | Citations drawer; caption “for physician review” (`i18n.test.js`) | Streaming partial answer state not shown on slow models |
| 10 | Single question field + send | — |

## Trials (`TrialsTab.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 4 | Intro cites physician review; no per-criterion tick/cross (API limitation) | **Access pathways** loaded via `access_pathway_loader` into `harness_check` graph are all `unreviewed` — UI shows match text but curation status should be more prominent |
| 9 | `graphDown` info alert when FalkorDB unavailable | — |

## Timeline (`TimelineTab.jsx`)

| Rule | How met | Gaps |
|------|---------|------|
| 8 | Stable list | No deep-link back from external sources |

## Component gallery / dev routes

| Rule | How met | Gaps |
|------|---------|------|
| 11 | Reduced motion preview (`ComponentGallery.jsx`) | Dev-only, not shipped to doctors in production nav |

## Cross-cutting

| Rule | Evidence | Gaps |
|------|----------|------|
| 1 | Design tokens, no celebratory motion on warnings | — |
| 2 | `Alert`, `Toast` levels (`components.test.jsx`) | Advisory level rarely used in production screens |
| 11 | `--motion-base` 180ms; reduced motion → 0ms (`highStakes.test.jsx`); high-contrast theme (`contrast.test.js`) | Some CSS animations in components.css not duration-asserted |

## Follow-ups (honest)

1. Access-pathway cards in Trials carry an "unreviewed" badge and the precedent strength; the Ask source drawer does not yet show `review_status` when an answer cites a pathway.
2. E2E connection/offline banner behaviour in browser (not just unit mocks).
3. Absolute session expiry messaging alongside idle warning.
4. Stronger visual distinction between **confirmed record** and **pending proposal** on Overview (beyond change list).
5. Ask claim verification checks that every cited source id came back from a tool call, not that the source text supports the sentence. In a live run a second claim reused the first claim's sources for different content. Add an entailment check (claim vs source summary) before a clinical pilot.
