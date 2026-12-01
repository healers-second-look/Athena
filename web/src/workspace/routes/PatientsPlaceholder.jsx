import { t } from '../i18n/index.js'
import { EmptyState } from '../components/EmptyState.jsx'

export function PatientsPlaceholder() {
  return <EmptyState message={t('placeholder.patients')} icon="groups" />
}