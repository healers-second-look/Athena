import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'
import { mapSignInError, useAuth } from '../auth/AuthProvider.jsx'
import { sanitizeNextPath } from '../auth/authPaths.js'
import { Icon } from '../components/Icon.jsx'
import { IconButton } from '../components/IconButton.jsx'

export function SignInScreen() {
  const { signIn } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      await signIn(email, password)
      const next = sanitizeNextPath(params.get('next'))
      navigate(next, { replace: true })
    } catch (err) {
      const mapped = mapSignInError(err)
      setError(t(mapped.key, mapped.vars))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="ws-auth ws-root">
      <div className="ws-auth-layout">
        <header className="ws-auth-brand">
          <Icon name="neurology" className="ws-auth-brand__mark" />
          <span className="ws-auth-brand__name">{t('app.name')}</span>
        </header>
        <p className="ws-auth-subtitle">{t('auth.signIn.subtitle')}</p>
        <form className="ws-auth-card" onSubmit={submit}>
          <h1 className="ws-page-title">{t('auth.signIn.title')}</h1>
          <div className="ws-auth-error-slot" aria-live="polite">
            {error ? <Alert level="caution">{error}</Alert> : null}
          </div>
          <label className="ws-field">
            <span className="ws-label">{t('auth.signIn.email')}</span>
            <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          <label className="ws-field">
            <span className="ws-label">{t('auth.signIn.password')}</span>
            <span className="ws-input-adorned">
              <input
                type={show ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <IconButton
                type="button"
                icon={show ? 'visibility_off' : 'visibility'}
                label={show ? t('auth.signIn.hidePassword') : t('auth.signIn.showPassword')}
                onClick={() => setShow((v) => !v)}
              />
            </span>
          </label>
          <Button type="submit" loading={loading} size="lg" className="ws-btn--block">
            {t('auth.signIn.submit')}
          </Button>
        </form>
      </div>
    </div>
  )
}