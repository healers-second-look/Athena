import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { ThemeProvider } from '../theme/ThemeProvider.jsx'
import { AskProvider } from './AskContext.jsx'
import { AskPanel } from './AskPanel.jsx'
import { AskAnswer } from './AskAnswer.jsx'
import { AskComposer } from './AskComposer.jsx'
import { buildSuggestedQuestions, refusalMessage } from './askUtils.js'
import { TrialsTab } from '../screens/case/TrialsTab.jsx'

vi.mock('../auth/AuthProvider.jsx', () => ({
  useAuth: () => ({ staff: { id: 'staff-1' } }),
}))

const askAthena = vi.fn()
const askGeneral = vi.fn()
const useThreads = vi.fn()
const useThread = vi.fn()
const useTrials = vi.fn()
const useAccessPathways = vi.fn()

vi.mock('../data/useResource.js', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    askAthena: (...args) => askAthena(...args),
    askGeneral: (...args) => askGeneral(...args),
    useThreads: (...args) => useThreads(...args),
    useThread: (...args) => useThread(...args),
    useTrials: (...args) => useTrials(...args),
    useAccessPathways: (...args) => useAccessPathways(...args),
  }
})

const summary = {
  cancer_type: 'breast cancer',
  current_state: {
    alterations: [{ gene: 'PIK3CA', variant: 'E542K' }],
    treatments: [{ regimen: 'palbociclib', action: 'started', line: 1 }],
    performance_status: { scale: 'ECOG', value: 1 },
  },
}

function wrap(ui) {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <AskProvider compact={false}>{ui}</AskProvider>
      </ThemeProvider>
    </MemoryRouter>,
  )
}

describe('ask workspace', () => {
  beforeEach(() => {
    useThreads.mockReturnValue({ data: { items: [] }, revalidate: vi.fn() })
    useThread.mockReturnValue({ data: null, revalidate: vi.fn() })
    askAthena.mockReset()
    vi.useFakeTimers({ shouldAdvanceTime: true })
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: false,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('builds suggested questions from case strip data', () => {
    const qs = buildSuggestedQuestions(summary)
    expect(qs.some((q) => q.includes('PIK3CA'))).toBe(true)
    expect(qs.some((q) => q.includes('palbociclib'))).toBe(true)
  })

  it('sends question with ctrl+enter and respects limit', async () => {
    askAthena.mockResolvedValue({
      thread_id: 'th-1',
      turn: { claims: [{ text: 'Answer', source_ids: ['civic:1'] }], sources: { 'civic:1': { title: 'Src' } } },
    })
    wrap(<AskPanel caseId="case-1" summary={summary} />)
    const input = screen.getByLabelText(/Your question/i)
    fireEvent.change(input, { target: { value: 'What is documented?' } })
  fireEvent.keyDown(input, { key: 'Enter', ctrlKey: true })
    await waitFor(() => expect(askAthena).toHaveBeenCalled())
    expect(askAthena.mock.calls[0][1].question).toBe('What is documented?')
  })

  it('shows refusal copy for each code', () => {
    expect(refusalMessage('no_verified_evidence')).toMatch(/verified evidence/i)
    expect(refusalMessage('budget_exhausted')).toMatch(/steps/i)
  })

  it('renders citation chips and opens source drawer', () => {
    wrap(
      <AskAnswer
        turn={{
          claims: [{ text: 'Claim text', source_ids: ['civic:1'] }],
          sources: { 'civic:1': { title: 'CIViC item', summary: 's', kind: 'evidence_item' } },
        }}
        onRephrase={() => {}}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /Source 1/i }))
    expect(screen.getByText('CIViC item')).toBeTruthy()
  })

  it('shows removed footer wording', () => {
    wrap(
      <AskAnswer
        turn={{
          claims: [{ text: 'Kept', source_ids: ['a'] }],
          dropped: [{ reason: 'uncited', text: 'Bad' }],
          sources: { a: { title: 'A' } },
        }}
        onRephrase={() => {}}
      />,
    )
    expect(screen.getByText(/1 claim shown/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Show removed/i }))
    expect(screen.getByText(/Removed/)).toBeTruthy()
  })

  it('handles 503 and 422 from ask', async () => {
    const { NetworkError, ValidationError } = await import('../api/errors.js')
    askAthena.mockRejectedValueOnce(new NetworkError('no model', { status: 503 }))
    wrap(<AskPanel caseId="case-1" summary={summary} />)
    fireEvent.change(screen.getByLabelText(/Your question/i), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }))
    await waitFor(() => expect(screen.getByText(/isn't set up/i)).toBeTruthy())
    askAthena.mockRejectedValueOnce(new ValidationError('identifier', { status: 422 }))
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }))
    await waitFor(() => expect(screen.getByText(/identifier/i)).toBeTruthy())
  })

  it('shows progress while pending', async () => {
    askAthena.mockImplementation(() => new Promise(() => {}))
    wrap(<AskPanel caseId="case-1" summary={summary} />)
    fireEvent.change(screen.getByLabelText(/Your question/i), { target: { value: 'Slow?' } })
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }))
    expect(screen.getByTestId('ask-pending')).toBeTruthy()
    vi.advanceTimersByTime(5000)
    const pending = screen.getByTestId('ask-pending')
    expect(pending.textContent).toMatch(/\(0:0\d\)/)
    expect(pending.textContent).toMatch(/Cancel/)
  })
})

describe('trials tab', () => {
  beforeEach(() => {
    useTrials.mockReturnValue({
      data: {
        items: [
          { trial_id: 'NCT0123', bucket: 'highly_compatible', reasons: ['PIK3CA present'], title: 'Trial A' },
        ],
        empty_reason: null,
      },
      loading: false,
      error: null,
    })
    useAccessPathways.mockReturnValue({
      data: { items: [{ pathway_id: 'p1', pathway_type: 'Named', instrument: 'CDSCO', description: 'Note', source_url: 'https://example.com' }] },
      loading: false,
      error: null,
    })
  })

  it('renders bucket chips and trial card', () => {
    wrap(<TrialsTab caseId="c1" summary={summary} />)
    expect(screen.getByRole('link', { name: 'NCT0123' })).toBeTruthy()
    expect(screen.getByText('Trial A')).toBeTruthy()
  })
})

describe('General question mode', () => {
  beforeEach(() => {
    useThreads.mockReturnValue({ data: { items: [] }, revalidate: vi.fn() })
    useThread.mockReturnValue({ data: null, revalidate: vi.fn() })
    askGeneral.mockReset()
    askAthena.mockReset()
  })

  it('switches to general mode, sends only the typed question and shows a cited answer', async () => {
    askGeneral.mockResolvedValue({
      pubmed_query: 'HER2-low AND breast',
      turn: {
        claims: [{ text: 'HER2-low is IHC 1+ or 2+/ISH-negative.', source_ids: ['pubmed:111'] }],
        dropped: [],
        refusal: null,
        sources: { 'pubmed:111': { kind: 'paper', title: 'HER2-low review', citation_url: 'https://pubmed.ncbi.nlm.nih.gov/111/' } },
        trace_id: 'abc',
      },
    })
    wrap(<AskPanel caseId="case-1" summary={summary} />)
    fireEvent.click(screen.getByRole('button', { name: 'General question' }))
    expect(screen.getByText(/Not about this patient/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your general question'), {
      target: { value: 'What is HER2-low?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByText(/HER2-low is IHC/)).toBeTruthy())
    expect(askGeneral).toHaveBeenCalledTimes(1)
    expect(askGeneral.mock.calls[0][0]).toEqual({ question: 'What is HER2-low?' })
    expect(askAthena).not.toHaveBeenCalled()
    expect(screen.getByText(/PubMed search used: HER2-low AND breast/)).toBeTruthy()
  })
})
