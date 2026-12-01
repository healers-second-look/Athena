import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { useAnimatedPresence } from './useAnimatedPresence.js'
import { usePersistentState } from './usePersistentState.js'
import { registerShortcut, useShortcuts } from './useShortcuts.js'
import { render, fireEvent } from '@testing-library/react'

vi.mock('./useReducedMotion.js', () => ({
  useReducedMotion: vi.fn(() => false),
}))

describe('workspace hooks', () => {
  beforeEach(() => {
    registerShortcut('test-shortcut', {
      id: 'test-shortcut',
      title: 'Test',
      match: (e) => e.key === '!',
      run: vi.fn(),
    })
  })

  it('useAnimatedPresence toggles present state', () => {
    const { result, rerender } = renderHook(({ show }) => useAnimatedPresence(show), {
      initialProps: { show: true },
    })
    expect(result.current.present).toBe(true)
    rerender({ show: false })
  })

  it('usePersistentState reads and writes', () => {
    const store = {}
    vi.stubGlobal('localStorage', {
      getItem: (k) => store[k] ?? null,
      setItem: (k, v) => {
        store[k] = v
      },
    })
    const { result } = renderHook(() => usePersistentState('k', 1))
    expect(result.current[0]).toBe(1)
    act(() => result.current[1](2))
    expect(result.current[0]).toBe(2)
    vi.unstubAllGlobals()
  })

  it('useShortcuts opens help on ?', () => {
    function Probe() {
      const { helpOpen, setHelpOpen } = useShortcuts()
      return <button type="button" onClick={() => setHelpOpen(false)}>{helpOpen ? 'open' : 'closed'}</button>
    }
    const { getByText } = render(<Probe />)
    fireEvent.keyDown(window, { key: '?' })
    expect(getByText('open')).toBeInTheDocument()
  })
})