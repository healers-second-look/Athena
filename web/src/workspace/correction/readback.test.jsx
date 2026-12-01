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