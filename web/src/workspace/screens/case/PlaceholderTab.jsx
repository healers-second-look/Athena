import { EmptyState } from '../../components/EmptyState.jsx'
import { t } from '../../i18n/index.js'

export function PlaceholderTab() {
  return <EmptyState message={t('case.placeholderTab')} icon="construction" />
}