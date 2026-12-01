import { t } from '../i18n/index.js'
import { useAnimatedPresence } from '../hooks/useAnimatedPresence.js'
import { Button } from './Button.jsx'

export function StickyActionBar({ count, onAction, visible }) {
  const { present, className } = useAnimatedPresence(visible && count > 0)
  if (!present) return null
  return (
    <div className={`ws-sticky-action ${className}`}>
      <span>{t('stickyAction.ready', { count })}</span>
      <Button variant="primary" onClick={onAction}>
        {t('button.confirm')}
      </Button>
    </div>
  )
}