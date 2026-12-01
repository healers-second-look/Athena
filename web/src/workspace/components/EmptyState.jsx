import { t } from '../i18n/index.js'
import { Icon } from './Icon.jsx'

export function EmptyState({ message, icon = 'inbox' }) {
  return (
    <div className="ws-empty">
      <Icon name={icon} className="ws-empty__icon" />
      <p>{message || t('empty.default')}</p>
    </div>
  )
}