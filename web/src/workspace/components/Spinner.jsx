import { Icon } from './Icon.jsx'

export function Spinner({ label }) {
  return (
    <span className="ws-spinner" role="status" aria-label={label || 'Loading'}>
      <Icon name="progress_activity" className="ws-spin" />
    </span>
  )
}