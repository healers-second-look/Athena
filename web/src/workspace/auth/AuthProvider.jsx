import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { bumpSessionGeneration, http, setCsrfToken, setUnauthorizedHandler } from '../api/http.js'
import { signInRedirectTarget } from './authPaths.js'
import { fetchBootstrapMe } from './sessionMe.js'
import {
  AuthError,
  LockedError,
  RateLimitError,
} from '../api/errors.js'
import { Dialog } from '../components/Dialog.jsx'
import { t } from '../i18n/index.js'
import { clearTypedDraft } from '../correction/correctionStorage.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const navigate = useNavigate()
  const [staff, setStaff] = useState(null)
  const [csrf, setCsrf] = useState(null)
  const [idleSeconds, setIdleSeconds] = useState(null)
  const [idleTimeoutS, setIdleTimeoutS] = useState(1800)
  const [loading, setLoading] = useState(true)
  const [idleWarningOpen, setIdleWarningOpen] = useState(false)
  const warned = useRef(false)

  const applySession = useCallback((data) => {
    if (!data) return
    bumpSessionGeneration()
    setStaff(data.staff)
    setCsrf(data.csrf_token)
    setCsrfToken(data.csrf_token)
    if (data.idle_timeout_s) setIdleTimeoutS(data.idle_timeout_s)
    if (data.seconds_until_idle_expiry != null) {
      setIdleSeconds(data.seconds_until_idle_expiry)
    } else if (data.idle_timeout_s) {
      setIdleSeconds(data.idle_timeout_s)
    }
  }, [])

  const refreshMe = useCallback(async ({ bootstrap = false } = {}) => {
    try {
      const data = bootstrap ? await fetchBootstrapMe() : await http.get('/api/auth/me', { silent401: true })
      applySession(data)
      return data
    } catch (err) {
      if (err instanceof AuthError) {
        setStaff(null)
        setCsrf(null)
        setCsrfToken(null)
      }
      throw err
    }
  }, [applySession])

  // react-router gives `navigate` a new identity on every route change, so keep
  // it in a ref: the session bootstrap below must run once per page load, not
  // again after sign-in navigates (re-running it reused a pre-sign-in 401 and
  // signed the doctor straight back out).
  const navigateRef = useRef(navigate)
  navigateRef.current = navigate

  useEffect(() => {
    setUnauthorizedHandler(() => {
      const target = signInRedirectTarget(window.location.pathname)
      if (!target) return
      navigateRef.current(target, { replace: true })
    })
    refreshMe({ bootstrap: true })
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [refreshMe])

  useEffect(() => {
    if (!staff || idleSeconds == null) return
    const id = setInterval(() => {
      setIdleSeconds((s) => (s == null ? s : Math.max(0, s - 1)))
    }, 1000)
    return () => clearInterval(id)
  }, [staff, idleSeconds])

  useEffect(() => {
    if (idleSeconds == null) return
    const warnAt = 120
    if (idleSeconds <= warnAt && idleSeconds > 0 && !warned.current) {
      warned.current = true
      setIdleWarningOpen(true)
    }
    if (idleSeconds === 0) {
      navigate('/w/session-expired', { replace: true })
    }
  }, [idleSeconds, navigate])

  const signIn = useCallback(
    async (email, password) => {
      const data = await http.post('/api/auth/login', { email, password })
      applySession(data)
      warned.current = false
      return data
    },
    [applySession],
  )

  const signOut = useCallback(async () => {
    try {
      await http.post('/api/auth/logout', {})
    } catch {
      /* ignore */
    }
    bumpSessionGeneration()
    clearTypedDraft()
    setStaff(null)
    setCsrf(null)
    setCsrfToken(null)
    setIdleSeconds(null)
    warned.current = false
    setIdleWarningOpen(false)
    navigate('/w/signed-out', { replace: true })
  }, [navigate])

  const staySignedIn = useCallback(async () => {
    const data = await http.post('/api/auth/refresh', {})
    applySession(data)
    warned.current = false
    setIdleWarningOpen(false)
  }, [applySession])

  const value = useMemo(
    () => ({
      staff,
      csrf,
      loading,
      idleSeconds,
      idleTimeoutS,
      signIn,
      signOut,
      staySignedIn,
      refreshMe,
    }),
    [staff, csrf, loading, idleSeconds, idleTimeoutS, signIn, signOut, staySignedIn, refreshMe],
  )

  return (
    <AuthContext.Provider value={value}>
      {children}
      <Dialog
        open={idleWarningOpen}
        title={t('auth.idleWarning.title')}
        body={t('auth.idleWarning.body', { minutes: 2 })}
        confirmLabel={t('auth.idleWarning.stay')}
        cancelLabel={t('auth.idleWarning.signOut')}
        onConfirm={staySignedIn}
        onCancel={signOut}
      />
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth requires AuthProvider')
  return ctx
}

export function mapSignInError(err) {
  if (err instanceof LockedError) return { key: 'auth.signIn.locked' }
  if (err instanceof RateLimitError) {
    return { key: 'auth.signIn.rateLimited', vars: { seconds: err.retryAfter || 60 } }
  }
  if (err instanceof AuthError) return { key: 'auth.signIn.invalid' }
  return { key: 'auth.signIn.networkError' }
}