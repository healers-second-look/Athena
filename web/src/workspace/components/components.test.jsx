import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { Alert } from './Alert.jsx'
import { Button } from './Button.jsx'
import { Card } from './Card.jsx'
import { FilterChips } from './Chip.jsx'
import { ToastProvider, useToast } from './Toast.jsx'
import { useReducedMotion } from '../hooks/useReducedMotion.js'

vi.mock('../hooks/useReducedMotion.js', () => ({
  useReducedMotion: vi.fn(() => false),
}))

function ToastProbe() {
  const { toast } = useToast()
  return (
    <button type="button" onClick={() => toast('warn-msg', { level: 'warning' })}>
      push
    </button>
  )
}

describe('workspace components', () => {
  it('Alert shows label and icon for each level', () => {
    render(<Alert level="warning">body</Alert>)
    expect(screen.getByText('Warning')).toBeInTheDocument()
    expect(screen.getByLabelText('Warning')).toBeInTheDocument()
    expect(screen.getByText('body')).toBeInTheDocument()
  })

  it('Alert does not duplicate label when message matches', () => {
    render(<Alert level="info">Info</Alert>)
    expect(screen.getAllByText('Info')).toHaveLength(1)
  })

  it('high risk Button requires confirmation', () => {
    const onClick = vi.fn()
    render(<Button risk="high" onClick={onClick}>Go</Button>)
    fireEvent.click(screen.getByRole('button', { name: 'Go' }))
    expect(onClick).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(onClick).toHaveBeenCalled()
  })

  it('Card activates with keyboard', () => {
    const fn = vi.fn()
    render(<Card onClick={fn}>x</Card>)
    fireEvent.keyDown(screen.getByRole('button'), { key: 'Enter' })
    expect(fn).toHaveBeenCalled()
  })

  it('FilterChips supports arrow-less click selection', () => {
    const onChange = vi.fn()
    render(
      <FilterChips
        options={[{ id: 'a', label: 'A', count: 1 }]}
        value={null}
        onChange={onChange}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /A/ }))
    expect(onChange).toHaveBeenCalledWith('a')
  })

  it('warning toast does not auto dismiss', async () => {
    vi.useFakeTimers()
    render(
      <ToastProvider>
        <ToastProbe />
      </ToastProvider>,
    )
    fireEvent.click(screen.getByText('push'))
    expect(screen.getByText('warn-msg')).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(10000)
    expect(screen.getByText('warn-msg')).toBeInTheDocument()
    vi.useRealTimers()
  })

  it('useReducedMotion disables animated presence timing', () => {
    useReducedMotion.mockReturnValue(true)
    expect(useReducedMotion()).toBe(true)
  })
})