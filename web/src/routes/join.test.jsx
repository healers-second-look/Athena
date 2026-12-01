import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi, beforeEach } from 'vitest'
import Join, { ENROLL_SESSION_KEY, normalizeInviteCode, retryAfterSeconds } from './Join.jsx'

const enrollCode = vi.fn()
const enrollResume = vi.fn()
const getStudyToken = vi.fn(() => '')

vi.mock('../api/studyClient.js', () => ({
  enrollCode: (...args) => enrollCode(...args),
  enrollResume: (...args) => enrollResume(...args),
  getStudyToken: () => getStudyToken(),
  setStudyToken: vi.fn(),
}))

describe('normalizeInviteCode', () => {
  it('formats compact codes', () => {
    expect(normalizeInviteCode('ath-abcd-ef')).toBe('ATH-ABCD-EF')
    expect(normalizeInviteCode('ATHABCD EF')).toBe('ATH-ABCD-EF')
  })
})

describe('Join', () => {
  beforeEach(() => {
    sessionStorage.clear()
    enrollCode.mockReset()
    getStudyToken.mockReturnValue('')
  })

  it('stores enrollment state and navigates on valid code', async () => {
    enrollCode.mockResolvedValue({
      enrollment_token: 'tok',
      consent_version: '0.1',
      consent_sha256: 'sha',
      consent_markdown: '# Consent',
      required_checkboxes: [{ id: 'read_understood', label: 'Read' }],
    })

    render(
      <MemoryRouter initialEntries={['/join']}>
        <Routes>
          <Route path="/join" element={<Join />} />
          <Route path="/join/consent" element={<p>Consent page</p>} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: 'ATH-ABCD-EF' } })
    fireEvent.click(screen.getByRole('button', { name: /continue/i }))

    await waitFor(() => expect(enrollCode).toHaveBeenCalled())
    const stored = JSON.parse(sessionStorage.getItem(ENROLL_SESSION_KEY))
    expect(stored.enrollment_token).toBe('tok')
    await waitFor(() => expect(screen.getByText('Consent page')).toBeInTheDocument())
  })

  it('shows resume form on 409', async () => {
    const err = new Error('used')
    err.status = 409
    enrollCode.mockRejectedValue(err)

    render(
      <MemoryRouter>
        <Join />
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: 'ATH-ABCD-EF' } })
    fireEvent.click(screen.getByRole('button', { name: /continue/i }))

    await waitFor(() => expect(screen.getByText(/already used/i)).toBeInTheDocument())
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
  })
})

describe('retryAfterSeconds', () => {
  it('reads the wait from a 429 body', () => {
    const body = JSON.stringify({ detail: { message: 'x', retry_after_seconds: 300 } })
    expect(retryAfterSeconds({ body })).toBe(300)
  })

  it('returns null for an unexpected body', () => {
    expect(retryAfterSeconds({ body: 'not json' })).toBeNull()
    expect(retryAfterSeconds({ body: JSON.stringify({ detail: 'too many' }) })).toBeNull()
  })
})

describe('Join lockout', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    enrollCode.mockReset()
    getStudyToken.mockReturnValue('')
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('counts down after too many wrong codes, then lets the doctor try again', async () => {
    const err = new Error('locked')
    err.status = 429
    err.body = JSON.stringify({ detail: { message: 'wait', retry_after_seconds: 300 } })
    enrollCode.mockRejectedValue(err)

    render(
      <MemoryRouter>
        <Join />
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: 'ATH-ABCD-EF' } })
    fireEvent.click(screen.getByRole('button', { name: /continue/i }))

    await waitFor(() => expect(screen.getByText(/try again in 5:00/i)).toBeInTheDocument())
    expect(screen.getByRole('button', { name: /continue/i })).toBeDisabled()

    await act(async () => {
      vi.advanceTimersByTime(61_000)
    })
    expect(screen.getByText(/try again in 3:59/i)).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(240_000)
    })
    expect(screen.queryByText(/try again in/i)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /continue/i })).not.toBeDisabled()
  })
})

describe('Join resume after withdrawal', () => {
  beforeEach(() => {
    enrollCode.mockReset()
    enrollResume.mockReset()
    getStudyToken.mockReturnValue('')
  })

  it('tells a withdrawn doctor they have withdrawn', async () => {
    const used = new Error('used')
    used.status = 409
    enrollCode.mockRejectedValue(used)
    const withdrawn = new Error('withdrawn')
    withdrawn.status = 403
    enrollResume.mockRejectedValue(withdrawn)

    render(
      <MemoryRouter>
        <Join />
      </MemoryRouter>,
    )
    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: 'ATH-ABCD-EF' } })
    fireEvent.click(screen.getByRole('button', { name: /continue/i }))
    await waitFor(() => expect(screen.getByLabelText(/email/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: 'pat@example.org' } })
    fireEvent.click(screen.getByRole('button', { name: /resume/i }))
    await waitFor(() => expect(screen.getByText(/you have withdrawn/i)).toBeInTheDocument())
  })
})
