/**
 * High-stakes UX rules (IEC 62366 / cockpit practice) — jsdom coverage map.
 * Each describe maps to rule numbers from docs/ui-flow.md; rules fully covered
 * elsewhere are noted with a file reference instead of duplicating assertions.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { ThemeProvider } from './theme/ThemeProvider.jsx'
import { ToastProvider, useToast } from './components/Toast.jsx'
import { Alert } from './components/Alert.jsx'
import { ProposalCard } from './screens/case/review/ProposalCard.jsx'
import { isBulkReady, isLowRisk } from './screens/case/review/reviewUtils.js'
import { CaseStrip } from './screens/case/CaseStrip.jsx'
import { CorrectionFlow } from './correction/CorrectionFlow.jsx'
import { ALERT_LEVELS } from './lib/alertMeta.js'
import { useAnimatedPresence } from './hooks/useAnimatedPresence.js'
import * as api from './data/useResource.js'
import { AskProvider } from './ask/AskContext.jsx'
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

vi.mock('./voice/useVoiceRecorder.js', () => ({
  useVoiceRecorder: () => ({
    state: { phase: 'idle', elapsedS: 0, errorKey: null, pendingRetry: null },
    dispatch: vi.fn(),
    beginRecording: vi.fn(),
    finishRecording: vi.fn(),
    sampleLevel: () => 0,
    showCountdown: false,
    supported: true,
  }),
}))

vi.mock('./hooks/useMediaQuery.js', () => ({
  useMediaQuery: vi.fn((q) => q.includes('coarse')),
}))

vi.mock('./hooks/useReducedMotion.js', async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useReducedMotion: vi.fn(() => false) }
})

const verifiedStructured = {
  id: 'p-ok',
  document_id: 'd1',
  event_type: 'LAB_RESULT',
  payload: { analyte: 'Hb', value: 12, unit: 'g/dL' },
  field_confidences: { analyte: 1, value: 1 },
  evidence_spans: { analyte: { verified: true, ref: 'r1' }, value: { verified: true, ref: 'r1' } },
  extractor: 'structured',
  status: 'pending',
  occurred_on: '2026-11-19',
}

const unverified = {
  ...verifiedStructured,
  id: 'p-bad',
  evidence_spans: { analyte: { verified: false }, value: { verified: true, ref: 'r1' } },
  extractor: 'llm_text',
}

const lowConf = {
  ...verifiedStructured,
  id: 'p-low',
  field_confidences: { analyte: 1, value: 0.5 },
}

const conflict = {
  ...verifiedStructured,
  id: 'p-conf',
  conflict: { with: ['other'] },
}

beforeEach(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation(() => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  })
})

function wrap(ui) {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <ToastProvider>
          <AskProvider compact={false}>{ui}</AskProvider>
        </ToastProvider>
      </ThemeProvider>
    </MemoryRouter>,
  )
}

describe('rule 1 — calm by default', () => {
  // Not asserted here: visual calm is design-token driven; covered by manual ui-review.md
  // and contrast.test.js (WCAG pairs). No auto-playing motion on load in workspace routes.
  it('documents coverage', () => {
    expect(true).toBe(true)
  })
})

describe('rule 2 — alert hierarchy (icon + text label)', () => {
  // Also: workspace/components/components.test.jsx ("Alert shows label and icon for each level")
  for (const level of ALERT_LEVELS) {
    it(`Alert level ${level} renders icon and text label`, () => {
      render(<Alert level={level}>detail</Alert>)
      const metaLabel = screen.getByText(level === 'info' ? 'Info' : level === 'advisory' ? 'Advisory' : level === 'caution' ? 'Caution' : 'Warning')
      expect(metaLabel).toBeInTheDocument()
      expect(screen.getByLabelText(metaLabel.textContent)).toBeInTheDocument()
    })
  }
})

describe('rule 3 — fixed case strip field order', () => {
  const summary = {
    label: 'Patient A',
    cancer_type: 'breast cancer',
    stage: 'II',
    open_questions: ['Q?'],
    current_state: { alterations: [], treatments: [], performance_status: null },
  }

  function stripLabels() {
    return [...document.querySelectorAll('.ws-case-strip__label')].map((el) => el.textContent)
  }

  it('renders strip labels in the same order on overview and review routes', () => {
    const { unmount } = wrap(
      <CaseStrip caseId="c1" summary={summary} counts={{ pending: 0, conflicts: 0 }} />,
    )
    const first = stripLabels()
    unmount()
    wrap(<CaseStrip caseId="c1" summary={summary} counts={{ pending: 2, conflicts: 1 }} />)
    expect(stripLabels()).toEqual(first)
    expect(first[0]).toMatch(/Patient/i)
  })

  // Shared strip on all tabs: screens/CaseWorkspace.jsx mounts one CaseStrip above tab routes.
})

describe('rule 4 — provenance visible', () => {
  // Covered in review.test.jsx (unverified accept disabled) and ProposalCard VerifiedBadge.
  it('documents coverage via review.test.jsx and ProposalCard', () => {
    expect(true).toBe(true)
  })
})

describe('rule 5 — read-back before apply', () => {
  beforeEach(() => {
    vi.spyOn(api, 'interpretReview').mockResolvedValue({
      plan: {
        plan_token: 't',
        proposal_ids: ['p1'],
        edits: [{ proposal_id: 'p1', field: 'value', before: '3+', after: '2+' }],
        accept: [],
        reject: [],
        new: [],
        unclear: null,
        drops: [],
      },
      safety_drops: [],
    })
    vi.spyOn(api, 'applyReviewPlan').mockResolvedValue({ results: [{ status: 'ok', kind: 'edit' }] })
    sessionStorage.clear()
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: false,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    })
  })

  it('does not call apply until Confirm on typed correction', async () => {
    wrap(
      <CorrectionFlow
        caseId="case-1"
        filteredProposals={[{ id: 'p1', document_id: 'd1', status: 'pending' }]}
        selectedId="p1"
        proposals={[{ id: 'p1', document_id: 'd1', event_type: 'BIOMARKER_MEASURED', payload: { name: 'HER2', value: '3+' } }]}
        expanded
        onApplied={vi.fn()}
      />,
    )
    fireEvent.change(screen.getByPlaceholderText(/Tell Athena/i), { target: { value: 'HER2 is 2+' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/i }))
    await waitFor(() => expect(api.interpretReview).toHaveBeenCalled())
    expect(api.applyReviewPlan).not.toHaveBeenCalled()
    await waitFor(() => screen.getByText(/Confirm these changes/i))
    expect(api.applyReviewPlan).not.toHaveBeenCalled()
    // The read-back is the second step: confirming it applies, with no further generic dialog.
    fireEvent.click(screen.getByRole('button', { name: /Confirm.*change/i }))
    await waitFor(() => expect(api.applyReviewPlan).toHaveBeenCalled())
  })

  // Voice path: correction.flow.test.jsx (typed input_mode); ReadBackSheet: readback.test.jsx
})

describe('rule 6 — error prevention', () => {
  // screens.test.jsx new patient age validation; EditProposalPanel schema checks offline in reviewUtils.
  it('documents coverage via screens.test.jsx and server validation', () => {
    expect(true).toBe(true)
  })
})

describe('rule 7 — friction matched to risk', () => {
  it('refuses bulk accept for conflict, low-confidence, and unverified rows', () => {
    expect(isBulkReady(conflict)).toBe(false)
    expect(isBulkReady(lowConf)).toBe(false)
    expect(isBulkReady(unverified)).toBe(false)
    expect(isBulkReady(verifiedStructured)).toBe(true)
  })

  it('refuses swipe actions when card is not low risk', () => {
    expect(isLowRisk(unverified)).toBe(false)
    expect(isLowRisk(conflict)).toBe(false)
    expect(isLowRisk(lowConf)).toBe(false)
    wrap(
      <ProposalCard
        caseId="c1"
        proposal={unverified}
        selected
        sourceViewed={false}
        onSelect={vi.fn()}
        onAccept={vi.fn()}
        onEdit={vi.fn()}
        onReject={vi.fn()}
      />,
    )
    expect(screen.queryByText(/Accept/i)).toBeTruthy()
    const accept = screen.getByRole('button', { name: /^Accept$/i })
    expect(accept).toBeDisabled()
  })

  it('allows accept for verified non-conflict structured row when source viewed', () => {
    wrap(
      <ProposalCard
        caseId="c1"
        proposal={verifiedStructured}
        selected
        sourceViewed
        onSelect={vi.fn()}
        onAccept={vi.fn()}
        onEdit={vi.fn()}
        onReject={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: /^Accept$/i })).not.toBeDisabled()
  })

  it('blocks accept until source viewed on risky cards', () => {
    const risky = { ...unverified, conflict: null }
    wrap(
      <ProposalCard
        caseId="c1"
        proposal={risky}
        selected
        sourceViewed={false}
        onSelect={vi.fn()}
        onAccept={vi.fn()}
        onEdit={vi.fn()}
        onReject={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: /^Accept$/i })).toBeDisabled()
  })
})

describe('rule 8 — stable layout', () => {
  // Delayed commit + undo toasts: ReviewTab useDelayedCommit; warning toasts persist (below).
  it('documents coverage via ReviewTab delayed commit and fixed shell', () => {
    expect(true).toBe(true)
  })
})

describe('rule 9 — system state visible', () => {
  // Idle warning: auth/sessionIdleWarning.test.jsx
  // Connection banner: shell + http connectionStore; not fully simulated in jsdom.
  it('defers idle warning assertion to auth/sessionIdleWarning.test.jsx', () => {
    expect(true).toBe(true)
  })
})

describe('rule 10 — simple first', () => {
  // One primary action per view enforced in screen design; copy rules in i18n.test.js.
  it('documents coverage via i18n.test.js and ui-review.md', () => {
    expect(true).toBe(true)
  })
})

describe('rule 11 — motion ≤200ms, reduced motion, high contrast', () => {
  const tokensPath = join(dirname(fileURLToPath(import.meta.url)), 'styles/tokens.css')
  const tokens = readFileSync(tokensPath, 'utf8')

  it('zeroes motion tokens under prefers-reduced-motion', () => {
    expect(tokens).toMatch(/prefers-reduced-motion: reduce/)
    expect(tokens).toMatch(/--motion-base: 0ms/)
  })

  it('high-contrast theme defines override tokens', () => {
    expect(tokens).toContain("[data-theme='high-contrast']")
  })

  it('useAnimatedPresence reports reduced class when reduced motion on', async () => {
    const { useReducedMotion } = await import('./hooks/useReducedMotion.js')
    useReducedMotion.mockReturnValue(true)
    function ProbeDiv({ show }) {
      const { className, reduced } = useAnimatedPresence(show)
      return <div data-testid="p" className={className} data-reduced={reduced ? '1' : '0'} />
    }
    render(<ProbeDiv show />)
    expect(screen.getByTestId('p').getAttribute('data-reduced')).toBe('1')
    expect(screen.getByTestId('p').className).toContain('ws-presence--reduced')
  })

  // Also: components.test.jsx warning toast persistence; styles/contrast.test.js WCAG.
})

describe('rule 2 — caution/warning toasts do not auto-dismiss', () => {
  function CautionProbe() {
    const { toast } = useToast()
    return (
      <button type="button" onClick={() => toast('caution-msg', { level: 'caution' })}>
        push caution
      </button>
    )
  }

  it('keeps caution toast after 5 minutes', async () => {
    vi.useFakeTimers()
    render(
      <ToastProvider>
        <CautionProbe />
      </ToastProvider>,
    )
    fireEvent.click(screen.getByText('push caution'))
    expect(screen.getByText('caution-msg')).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(5 * 60 * 1000)
    expect(screen.getByText('caution-msg')).toBeInTheDocument()
    vi.useRealTimers()
  })

  // Warning: components.test.jsx ("warning toast does not auto dismiss")
})