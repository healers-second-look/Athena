import { t } from '../i18n/index.js'

export const ALERT_LEVELS = ['info', 'advisory', 'caution', 'warning']

export function alertMeta(level) {
  const labels = {
    info: t('alert.info'),
    advisory: t('alert.advisory'),
    caution: t('alert.caution'),
    warning: t('alert.warning'),
  }
  const icons = {
    info: 'info',
    advisory: 'tips_and_updates',
    caution: 'warning',
    warning: 'report',
  }
  return {
    level,
    label: labels[level] || level,
    icon: icons[level] || 'info',
    className: `ws-alert--${level}`,
  }
}