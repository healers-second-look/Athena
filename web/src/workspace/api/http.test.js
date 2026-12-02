import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  bumpSessionGeneration,
  getSessionGeneration,
  http,
  setCsrfToken,
  setUnauthorizedHandler,
  connectionStore,
} from './http.js'
import { AuthError, ForbiddenError, NetworkError } from './errors.js'

describe('http client', () => {
  beforeEach(() => {
    setCsrfToken('csrf-test')
    vi.stubGlobal('fetch', vi.fn())
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('sends CSRF on POST only', async () => {
    fetch.mockResolvedValue({
      ok: true,
      headers: { get: () => 'application/json' },
      json: async () => ({}),
    })
    await http.post('/api/auth/logout', {})
    const [, init] = fetch.mock.calls[0]
    expect(init.headers['X-CSRF-Token']).toBe('csrf-test')
    expect(init.credentials).toBe('include')

    await http.get('/api/auth/me')
    const [, getInit] = fetch.mock.calls[1]
    expect(getInit.headers['X-CSRF-Token']).toBeUndefined()
  })

  it('ignores stale 401 after session bump', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    let finish
    fetch.mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = () =>
            resolve({
              ok: false,
              status: 401,
              headers: { get: () => 'application/json' },
              json: async () => ({}),
            })
        }),
    )
    const inflight = http.get('/api/cases/x')
    bumpSessionGeneration()
    finish()
    await expect(inflight).rejects.toBeTruthy()
    expect(handler).not.toHaveBeenCalled()
  })

  it('does not run 401 handler when silent401', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetch.mockResolvedValue({
      ok: false,
      status: 401,
      headers: { get: () => 'application/json' },
      json: async () => ({}),
    })
    await expect(http.get('/api/auth/me', { silent401: true })).rejects.toBeInstanceOf(AuthError)
    expect(handler).not.toHaveBeenCalled()
  })

  it('maps 403 to ForbiddenError', async () => {
    fetch.mockResolvedValue({
      ok: false,
      status: 403,
      headers: { get: () => 'application/json' },
      json: async () => ({ detail: 'nope' }),
    })
    await expect(http.get('/api/x')).rejects.toBeInstanceOf(ForbiddenError)
  })

  it('calls unauthorized handler on 401', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetch.mockResolvedValue({
      ok: false,
      status: 401,
      headers: { get: () => 'application/json' },
      json: async () => ({}),
    })
    await expect(http.get('/api/auth/me')).rejects.toBeInstanceOf(AuthError)
    expect(handler).toHaveBeenCalled()
  })

  it('retries GET on network failure', async () => {
    fetch
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValue({
        ok: true,
        status: 200,
        headers: { get: () => 'application/json' },
        json: async () => ({ ok: true }),
      })
    const data = await http.get('/api/health')
    expect(data.ok).toBe(true)
    expect(fetch.mock.calls.length).toBeGreaterThan(1)
  })

  it('does not retry POST', async () => {
    fetch.mockRejectedValue(new Error('offline'))
    await expect(http.post('/api/auth/login', {})).rejects.toBeInstanceOf(NetworkError)
    expect(fetch.mock.calls.length).toBe(1)
  })
})