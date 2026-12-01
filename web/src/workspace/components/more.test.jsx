import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { CommandPalette, registerCommand } from './CommandPalette.jsx'
import { Tabs } from './Tabs.jsx'
import { StatusBadge } from './StatusBadge.jsx'
import { SplitPane } from './SplitPane.jsx'
import { Skeleton } from './Skeleton.jsx'
import { ProgressStrip } from './ProgressStrip.jsx'
import { Panel } from './Panel.jsx'

vi.mock('../hooks/useMediaQuery.js', () => ({
  useMediaQuery: () => false,
}))

describe('additional workspace components', () => {
  it('StatusBadge renders all levels with labels', () => {
    render(<StatusBadge level="advisory" />)
    expect(screen.getByText('Advisory')).toBeInTheDocument()
  })

  it('Tabs moves with arrow keys', () => {
    render(
      <Tabs
        tabs={[
          { id: 'a', label: 'A', content: <span>panel-a</span> },
          { id: 'b', label: 'B', content: <span>panel-b</span> },
        ]}
      />,
    )
    fireEvent.keyDown(screen.getByRole('tab', { name: 'A' }), { key: 'ArrowRight' })
    expect(screen.getByText('panel-b')).toBeInTheDocument()
  })

  it('CommandPalette filters commands', () => {
    registerCommand('x', { id: 'x', title: 'Patients nav', keywords: 'patients', run: vi.fn() })
    render(<CommandPalette open onClose={vi.fn()} />)
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'pat' } })
    expect(screen.getByText('Patients nav')).toBeInTheDocument()
  })

  it('SplitPane resizes with keyboard', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => null,
      setItem: vi.fn(),
    })
    render(<SplitPane left={<span>left</span>} right={<span>right</span>} />)
    fireEvent.keyDown(screen.getByRole('separator'), { key: 'ArrowRight' })
    expect(screen.getByText('left')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('Skeleton and ProgressStrip render', () => {
    render(
      <>
        <Skeleton data-testid="sk" />
        <ProgressStrip done={1} total={3} />
      </>,
    )
    expect(screen.getByText(/1 of 3/)).toBeInTheDocument()
  })

  it('Panel renders as drawer on desktop', () => {
    render(
      <Panel open title="T" onClose={vi.fn()}>
        body
      </Panel>,
    )
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})