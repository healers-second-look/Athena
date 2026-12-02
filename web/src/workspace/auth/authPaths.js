const AUTH_PATHS = new Set(['/w/sign-in', '/w/session-expired', '/w/signed-out'])

export function isAuthScreenPath(pathname) {
  if (!pathname) return false
  const base = pathname.split('?')[0].replace(/\/$/, '') || '/'
  return AUTH_PATHS.has(base)
}

/** Post-login and 401 redirect: only non-auth `/w/...` paths. */
export function sanitizeNextPath(raw) {
  const fallback = '/w'
  if (!raw || typeof raw !== 'string') return fallback
  let path = raw.trim()
  if (path.includes('://')) {
    try {
      const u = new URL(path, window.location.origin)
      if (u.origin !== window.location.origin) return fallback
      path = u.pathname
    } catch {
      return fallback
    }
  }
  const pathOnly = path.split('?')[0]
  if (pathOnly !== '/w' && !pathOnly.startsWith('/w/')) return fallback
  if (isAuthScreenPath(pathOnly)) return fallback
  if (/%2Fw%2Fsign-in/i.test(raw) || path.includes('/w/sign-in')) return fallback
  return pathOnly
}

export function isOnAuthScreen() {
  if (typeof window === 'undefined') return false
  return isAuthScreenPath(window.location.pathname)
}

/** Returns null when redirect should not run (already on auth screen). */
export function signInRedirectTarget(pathname) {
  if (isAuthScreenPath(pathname)) return null
  return `/w/sign-in?next=${encodeURIComponent(sanitizeNextPath(pathname))}`
}