import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { ThemeProvider } from '../theme/ThemeProvider.jsx'
import { ReadBackSheet } from './ReadBackSheet.jsx'

const plan = {
  plan_token: 't',
  proposal_ids: ['p1'],
  edits: [{ proposal_id: 'p1', field: 'value', before: '3+', after: '2+' }],
  accept: [],
  reject: [],
  new: [{ event_type: 'COMORBIDITY', fields: { condition: 'Type 2 diabetes' } }],
  unclear: 'maybe labs',
  drops: [{ kind: 'drop', detail: 'x', reason: 'off_screen' }],
}

describe('ReadBackSheet', () => {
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

  it('renders kinds, unclear, drops, and toggles count', () => {
    const sel = new Set(['edit:p1:value', 'new:COMORBIDITY:{"condition":"Type 2 diabetes"}'])
    const onToggle = vi.fn()
    render(
      <ThemeProvider>
        <ReadBackSheet
          open
          onClose={vi.fn()}
          plan={plan}
          safetyDrops={[{ kind: 'safety', detail: 'bad', reason: 'field' }]}
          selection={sel}
          proposalsById={{
            p1: {
              id: 'p1',
              event_type: 'BIOMARKER_MEASURED',
              payload: { name: 'HER2', value: '3+' },
            },
          }}
          onToggle={onToggle}
          onConfirm={vi.fn()}
          onTryAgain={vi.fn()}
          applying={false}
        />
      </ThemeProvider>,
    )
    expect(screen.getByText(/Confirm these changes/i)).toBeTruthy()
    expect(screen.getByText(/wasn't sure/i)).toBeTruthy()
    const boxes = screen.getAllByRole('checkbox')
    fireEvent.click(boxes[0])
    expect(onToggle).toHaveBeenCalled()
    const confirm = screen.getByRole('button', { name: /Confirm 2 changes/i })
    expect(confirm).toBeTruthy()
  })
})
describe('ReadBackSheet dates for undated facts', () => {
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

  const acceptPlan = {
    plan_token: 't',
    proposal_ids: ['k1'],
    edits: [],
    accept: [{ proposal_id: 'k1' }],
    reject: [],
    new: [],
    unclear: null,
    drops: [],
  }
  const proposals = {
    k1: { id: 'k1', event_type: 'BIOMARKER_MEASURED', payload: { name: 'Ki-67', value: '25%' } },
  }

  it('asks for a date and keeps Confirm off until one is given', () => {
    const onConfirm = vi.fn()
    const { rerender } = render(
      <ThemeProvider>
        <ReadBackSheet
          open
          onClose={vi.fn()}
          plan={acceptPlan}
          selection={new Set(['accept:k1'])}
          proposalsById={proposals}
          onToggle={vi.fn()}
          onConfirm={onConfirm}
          acceptDates={{}}
          onAcceptDate={vi.fn()}
        />
      </ThemeProvider>,
    )
    expect(screen.getByText(/Date of this result/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Confirm/ })).toBeDisabled()
    rerender(
      <ThemeProvider>
        <ReadBackSheet
          open
          onClose={vi.fn()}
          plan={acceptPlan}
          selection={new Set(['accept:k1'])}
          proposalsById={proposals}
          onToggle={vi.fn()}
          onConfirm={onConfirm}
          acceptDates={{ k1: '2023-03-16' }}
          onAcceptDate={vi.fn()}
        />
      </ThemeProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: /Confirm/ }))
    expect(onConfirm).toHaveBeenCalled()
  })
})
