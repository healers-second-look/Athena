import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchBootstrapMe, resetBootstrapMeForTests } from './sessionMe.js'

vi.mock('../api/http.js', () => ({
  http: { get: vi.fn(() => Promise.resolve({ staff: null })) },
}))

import { http } from '../api/http.js'

describe('fetchBootstrapMe', () => {
  beforeEach(() => {
    resetBootstrapMeForTests()
    vi.clearAllMocks()
  })

  it('dedupes concurrent bootstrap calls', async () => {
    const a = fetchBootstrapMe()
    const b = fetchBootstrapMe()
    await Promise.all([a, b])
    expect(http.get).toHaveBeenCalledTimes(1)
    expect(http.get).toHaveBeenCalledWith('/api/auth/me', { silent401: true })
  })
})