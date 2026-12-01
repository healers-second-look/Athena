import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { ThemeProvider } from '../../../theme/ThemeProvider.jsx'
import { ToastProvider } from '../../../components/Toast.jsx'
import { ReviewTab } from './ReviewTab.jsx'
import { AskProvider } from '../../../ask/AskContext.jsx'
import { cardShowsVerified, isLowRisk } from './reviewUtils.js'

vi.mock('../../../data/useResource.js', () => ({
  useProposals: vi.fn(() => ({
    data: [
      {
        id: 'p1',
        document_id: 'd1',
        event_type: 'BIOMARKER_MEASURED',
        payload: { name: 'HER2', value: '3+' },
        field_confidences: { name: 1, value: 1 },
        evidence_spans: { name: { verified: true }, value: { verified: false } },
        extractor: 'llm_text',
        status: 'pending',
        low_confidence_fields: [],
      },
      {
        id: 'p2',
        document_id: 'd1',
        event_type: 'LAB_RESULT',
        payload: { analyte: 'Hb', value: 9.8, unit: 'g/dL' },
        field_confidences: { analyte: 1, value: 1 },
        evidence_spans: { analyte: { verified: true }, value: { verified: true } },
        extractor: 'structured',
        status: 'pending',
        low_confidence_fields: [],
      },
    ],
    revalidate: vi.fn(),
  })),
  useDocuments: vi.fn(() => ({ data: [{ id: 'd1', kind: 'pdf', page_count: 0 }], revalidate: vi.fn() })),
  useDocument: vi.fn(() => ({ data: { id: 'd1', deid_text: 'HER2 positive' } })),
  bulkAcceptProposals: vi.fn(),
  acceptProposal: vi.fn(),
  rejectProposal: vi.fn(),
  useEventTypeSchema: vi.fn(() => ({ data: [] })),
  useCase: vi.fn(() => ({ data: { timeline: [], current_state: {} } })),
}))

vi.mock('../../../hooks/useMediaQuery.js', () => ({
  useMediaQuery: vi.fn(() => true),
}))

vi.mock('../CaseUploadContext.jsx', () => ({
  useCaseUpload: () => ({ openUpload: vi.fn() }),
}))

vi.mock('../../../correction/CorrectionFlow.jsx', () => ({
  CorrectionFlow: () => null,
  useCorrectionExpand: () => ({ open: false, setOpen: vi.fn() }),
}))

describe('ReviewTab', () => {
  beforeEach(() => {
    vi.clearAllMocks()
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
  })

  it('disables accept for unverified cards', () => {
    render(
      <MemoryRouter>
        <ThemeProvider>
          <ToastProvider>
            <AskProvider compact={false}>
              <ReviewTab caseId="case-1" />
            </AskProvider>
          </ToastProvider>
        </ThemeProvider>
      </MemoryRouter>,
    )
    expect(isLowRisk({ conflict: null, low_confidence_fields: [], field_confidences: { a: 1 }, evidence_spans: { a: { verified: false } } })).toBe(false)
    const acceptButtons = screen.getAllByRole('button', { name: /Accept/i })
    expect(acceptButtons[0]).toBeDisabled()
  })
})