import { alertMeta } from '../lib/alertMeta.js'
import { Icon } from './Icon.jsx'

export function StatusBadge({ level = 'info', className = '' }) {
  const meta = alertMeta(level)
  return (
    <span className={`ws-status-badge ${meta.className} ${className}`}>
      <Icon name={meta.icon} className="ws-status-badge__icon" label={meta.label} />
      <span>{meta.label}</span>
    </span>
  )
}