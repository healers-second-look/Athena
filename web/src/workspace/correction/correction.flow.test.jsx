import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { ThemeProvider } from '../theme/ThemeProvider.jsx'
import { ToastProvider } from '../components/Toast.jsx'
import { CorrectionFlow } from './CorrectionFlow.jsx'
import * as api from '../data/useResource.js'

vi.mock('../voice/useVoiceRecorder.js', () => ({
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

describe('CorrectionFlow typed path', () => {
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

  it('sends typed instruction with input_mode typed', async () => {
    render(
      <ThemeProvider>
        <ToastProvider>
          <CorrectionFlow
            caseId="case-1"
            filteredProposals={[{ id: 'p1', document_id: 'd1', status: 'pending' }]}
            selectedId="p1"
            proposals={[
              {
                id: 'p1',
                document_id: 'd1',
                event_type: 'BIOMARKER_MEASURED',
                payload: { name: 'HER2', value: '3+' },
              },
            ]}
            expanded
            onApplied={vi.fn()}
          />
        </ToastProvider>
      </ThemeProvider>,
    )
    const input = screen.getByPlaceholderText(/Tell Athena/i)
    fireEvent.change(input, { target: { value: 'HER2 is 2+' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/i }))
    await waitFor(() => expect(api.interpretReview).toHaveBeenCalled())
    expect(api.interpretReview.mock.calls[0][1].input_mode).toBe('typed')
    await waitFor(() => screen.getByText(/Confirm these changes/i))
  })
})