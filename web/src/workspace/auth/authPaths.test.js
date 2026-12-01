import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { isAuthScreenPath, isOnAuthScreen, sanitizeNextPath, signInRedirectTarget } from './authPaths.js'

describe('authPaths', () => {
  beforeEach(() => {
    vi.stubGlobal('window', { location: { pathname: '/w/sign-in', origin: 'http://localhost:5180' } })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('detects auth screens', () => {
    expect(isAuthScreenPath('/w/sign-in')).toBe(true)
    expect(isAuthScreenPath('/w/patients')).toBe(false)
    expect(isOnAuthScreen()).toBe(true)
  })

  it('skips sign-in redirect on auth screens', () => {
    expect(signInRedirectTarget('/w/sign-in')).toBeNull()
    expect(signInRedirectTarget('/w/ui')).toMatch(/^\/w\/sign-in\?next=%2Fw%2Fui$/)
  })

  it('sanitizes polluted next params', () => {
    expect(sanitizeNextPath('/w/sign-in?next=/w/sign-in')).toBe('/w')
    expect(sanitizeNextPath('/w/sign-in')).toBe('/w')
    expect(sanitizeNextPath('/w/ui')).toBe('/w/ui')
    expect(sanitizeNextPath('/chat')).toBe('/w')
    expect(sanitizeNextPath(null)).toBe('/w')
  })
})