import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { PatientsScreen } from './PatientsScreen.jsx'
import { NewPatientPanel } from './NewPatientPanel.jsx'
import { CaseStrip } from './case/CaseStrip.jsx'
import { OverviewTab } from './case/OverviewTab.jsx'
import { AskProvider } from '../ask/AskContext.jsx'
import { ToastProvider } from '../components/Toast.jsx'
import { ThemeProvider } from '../theme/ThemeProvider.jsx'

vi.mock('../auth/AuthProvider.jsx', () => ({
  useAuth: () => ({ staff: { id: 'staff-1' } }),
}))

vi.mock('../api/http.js', () => ({
  http: { get: vi.fn(), post: vi.fn() },
  connectionStore: { online: true, serverReachable: true, listeners: new Set(), emit: () => {} },
  setCsrfToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
}))

vi.mock('../data/useResource.js', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useCases: vi.fn(),
    useCase: vi.fn(),
    useChanges: vi.fn(),
    useTimeline: vi.fn(),
    useProposalCounts: vi.fn(),
    createCase: vi.fn(() => Promise.resolve({ id: 'case-1' })),
    appendCaseEvent: vi.fn(),
    markCaseSeen: vi.fn(() => Promise.resolve()),
  }
})

import { useCases } from '../data/useResource.js'

const sampleCase = {
  id: 'case-1',
  label: 'Demo · Breast 01',
  cancer_type: 'breast cancer',
  stage: 'IIIA',
  age_years: 52,
  last_activity_at: new Date().toISOString(),
  counts: { pending_proposals: 2, conflicts: 1, unseen_changes: 1 },
  needs_review: true,
}

function wrap(ui) {
  return render(
    <MemoryRouter initialEntries={['/w']}>
      <ThemeProvider>
        <ToastProvider>
          <Routes>
            <Route path="/w/*" element={ui} />
            <Route path="/w/cases/:id" element={<div>case</div>} />
          </Routes>
        </ToastProvider>
      </ThemeProvider>
    </MemoryRouter>,
  )
}

describe('workspace screens', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    useCases.mockReturnValue({
      data: { items: [sampleCase], next_cursor: null },
      loading: false,
      error: null,
      alertLevel: null,
      revalidate: vi.fn(),
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('renders patient cards and debounced search', async () => {
    wrap(<PatientsScreen />)
    expect(screen.getByText('Demo · Breast 01')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'lung' } })
    vi.advanceTimersByTime(250)
    await waitFor(() => expect(useCases).toHaveBeenCalled())
  })

  it('validates new patient age inline', () => {
    wrap(<NewPatientPanel open onClose={() => {}} />)
    fireEvent.change(screen.getByRole('spinbutton'), { target: { value: '150' } })
    expect(screen.getByText(/Enter an age between 0 and 120/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create patient/i })).toBeDisabled()
  })

  it('case strip keeps fixed fields and placeholders', () => {
    wrap(
      <CaseStrip
        caseId="case-1"
        summary={{
          label: 'A',
          cancer_type: 'breast cancer',
          stage: 'II',
          open_questions: ['Should we add adjuvant therapy?'],
          current_state: { alterations: [], treatments: [], performance_status: null },
        }}
        counts={{ pending: 1, conflicts: 0 }}
      />,
    )
    expect(screen.getByTestId('strip-label')).toBeInTheDocument()
    expect(screen.getAllByText('Not recorded').length).toBeGreaterThan(0)
  })

  it('overview shows mark as seen for changes', async () => {
    const onSeen = vi.fn()
    wrap(
      <AskProvider compact={false}>
        <OverviewTab
          caseId="case-1"
          summary={{ current_state: { alterations: [], labs: [] }, open_questions: [] }}
          changes={{ changes: [{ summary: 'New lab', triggering_event_id: 'e1' }] }}
          onSeen={onSeen}
        />
      </AskProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: /Mark as seen/i }))
    await waitFor(() => expect(onSeen).toHaveBeenCalled())
  })
})