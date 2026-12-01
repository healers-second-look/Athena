import { t } from '../i18n/index.js'

export function ProgressStrip({ done, total }) {
  const pct = total ? Math.min(100, Math.round((done / total) * 100)) : 0
  return (
    <div className="ws-progress-strip" aria-label={t('progress.reviewed', { done, total })}>
      <div className="ws-progress-strip__bar" style={{ width: `${pct}%` }} />
      <span className="ws-progress-strip__label">{t('progress.reviewed', { done, total })}</span>
    </div>
  )
}