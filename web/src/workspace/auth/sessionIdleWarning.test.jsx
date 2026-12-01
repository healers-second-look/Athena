import { act, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { AuthProvider } from './AuthProvider.jsx'

vi.mock('../api/http.js', async () => {
  const errors = await import('../api/errors.js')
  return {
    http: {
      get: vi.fn(async () => {
        throw new errors.AuthError()
      }),
      post: vi.fn(),
    },
    setCsrfToken: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
    bumpSessionGeneration: vi.fn(),
  }
})

vi.mock('./sessionMe.js', () => ({
  fetchBootstrapMe: vi.fn(async () => ({
    staff: { id: 's1', display_name: 'Dr Test', role: 'doctor' },
    csrf_token: 'csrf',
    idle_timeout_s: 1800,
    seconds_until_idle_expiry: 125,
  })),
}))

describe('session idle warning (rule 9)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('opens stay-signed-in dialog before idle expiry', async () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <div>child</div>
        </AuthProvider>
      </MemoryRouter>,
    )
    await act(async () => {
      await vi.runOnlyPendingTimersAsync()
    })
    await act(async () => {
      vi.advanceTimersByTime(6000)
    })
    expect(screen.getByRole('button', { name: 'Stay signed in' })).toBeInTheDocument()
  })
})