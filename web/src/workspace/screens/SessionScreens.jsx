import { Link } from 'react-router-dom'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'

export function SessionExpiredScreen() {
  return (
    <div className="ws-auth ws-root">
      <div className="ws-auth-card">
        <h1>{t('auth.sessionExpired.title')}</h1>
        <p className="ws-muted">{t('auth.sessionExpired.body')}</p>
        <Link to="/w/sign-in">
          <Button>{t('auth.signIn.submit')}</Button>
        </Link>
      </div>
    </div>
  )
}

export function SignedOutScreen() {
  return (
    <div className="ws-auth ws-root">
      <div className="ws-auth-card">
        <h1>{t('auth.signedOut.title')}</h1>
        <p className="ws-muted">{t('auth.signedOut.body')}</p>
        <Link to="/w/sign-in">
          <Button>{t('auth.signIn.submit')}</Button>
        </Link>
      </div>
    </div>
  )
}