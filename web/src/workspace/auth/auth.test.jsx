import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider, mapSignInError } from './AuthProvider.jsx'
import { RequireAuth } from './RequireAuth.jsx'
import { LockedError, RateLimitError, AuthError } from '../api/errors.js'

vi.mock('../api/http.js', () => ({
  http: {
    get: vi.fn(),
    post: vi.fn(),
  },
  setCsrfToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
}))

vi.mock('./sessionMe.js', () => ({
  fetchBootstrapMe: vi.fn(() => Promise.reject(new AuthError())),
}))

import { http } from '../api/http.js'

describe('auth', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    http.get.mockRejectedValue(new AuthError())
  })

  it('RequireAuth redirects when unsigned', async () => {
    render(
      <MemoryRouter initialEntries={['/w']}>
        <AuthProvider>
          <Routes>
            <Route path="/w/sign-in" element={<div>sign-in</div>} />
            <Route
              path="/w"
              element={
                <RequireAuth>
                  <div>secret</div>
                </RequireAuth>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getByText('sign-in')).toBeInTheDocument())
  })

  it('maps sign-in errors', () => {
    expect(mapSignInError(new LockedError()).key).toBe('auth.signIn.locked')
    expect(mapSignInError(new RateLimitError('', { retryAfter: 9 })).vars.seconds).toBe(9)
  })
})