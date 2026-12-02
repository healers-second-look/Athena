import { act, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

vi.mock('../api/http.js', async () => {
  const errors = await import('../api/errors.js')
  return {
    http: {
      get: vi.fn(async () => {
        throw new errors.AuthError('not signed in', { status: 401 })
      }),
      post: vi.fn(async () => ({
        staff: { id: 's1', display_name: 'Dr Test', role: 'doctor' },
        csrf_token: 'csrf',
        idle_timeout_s: 1800,
        expires_at: '2099-01-01T00:00:00Z',
      })),
    },
    setCsrfToken: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
    bumpSessionGeneration: vi.fn(),
  }
})

import { AuthProvider, useAuth } from './AuthProvider.jsx'
import { RequireAuth } from './RequireAuth.jsx'

function SignIn() {
  const { signIn } = useAuth()
  const navigate = useNavigate()
  return (
    <button
      type="button"
      onClick={async () => {
        await signIn('a@b.c', 'pw')
        navigate('/w/cases/1', { replace: true })
      }}
    >
      go
    </button>
  )
}

describe('sign-in after a 401 bootstrap', () => {
  it('stays on the protected page instead of bouncing back to sign-in', async () => {
    render(
      <MemoryRouter initialEntries={['/w/sign-in']}>
        <AuthProvider>
          <Routes>
            <Route path="/w/sign-in" element={<SignIn />} />
            <Route
              path="/w/cases/:id"
              element={
                <RequireAuth>
                  <div>case page</div>
                </RequireAuth>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    const button = await screen.findByText('go')
    await act(async () => {
      button.click()
    })
    await waitFor(() => expect(screen.getByText('case page')).toBeTruthy())
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.queryByText('go')).toBeNull()
  })
})
