import { alertMeta } from '../lib/alertMeta.js'
import { Icon } from './Icon.jsx'

export function Alert({ level = 'info', children, className = '' }) {
  const meta = alertMeta(level)
  const message =
    children != null && String(children).trim() !== '' && String(children).trim() !== meta.label
      ? children
      : null
  return (
    <div className={`ws-alert ${meta.className} ${className}`} role={level === 'warning' || level === 'caution' ? 'alert' : 'status'}>
      <Icon name={meta.icon} className="ws-alert__icon" label={meta.label} />
      <div className="ws-alert__body">
        <span className="ws-alert__label">{meta.label}</span>
        {message ? <div className="ws-alert__content">{message}</div> : null}
      </div>
    </div>
  )
}