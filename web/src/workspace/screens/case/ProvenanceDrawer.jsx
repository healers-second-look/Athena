import { createContext, useContext } from 'react'
import { Panel } from '../../components/Panel.jsx'
import { Icon } from '../../components/Icon.jsx'
import { documentLabel } from './review/reviewUtils.js'
import { t } from '../../i18n/index.js'
import { useAuth } from '../../auth/AuthProvider.jsx'

export function ProvenanceDrawer({ open, onClose, fact }) {
  const { staff } = useAuth()
  const source = fact?.source
  if (!open || !source) return null

  const selfAccepted =
    source.recorded_by_kind === 'staff' &&
    staff?.id &&
    source.recorded_by_id &&
    String(staff.id) === String(source.recorded_by_id)

  return (
    <Panel open={open} onClose={onClose} title={t('sourceDetail.title')}>
      <dl className="ws-prov-drawer">
        <dt>{t('sourceDetail.kind')}</dt>
        <dd>{t(`sourceDetail.kind.${source.kind}`)}</dd>
        {source.document_id ? (
          <>
            <dt>{t('sourceDetail.documentId')}</dt>
            <dd>{source.document_id}</dd>
          </>
        ) : null}
        {source.proposal_id ? (
          <>
            <dt>{t('sourceDetail.proposalId')}</dt>
            <dd>{source.proposal_id}</dd>
          </>
        ) : null}
        {fact.occurred_at ? (
          <>
            <dt>{t('sourceDetail.occurredAt')}</dt>
            <dd>{new Date(fact.occurred_at).toLocaleDateString()}</dd>
          </>
        ) : null}
        {source.extractor ? (
          <>
            <dt>{t('sourceDetail.extractor')}</dt>
            <dd>{source.extractor}</dd>
          </>
        ) : null}
        <dt>{t('sourceDetail.confirmed')}</dt>
        <dd>
          {source.proposal_id || source.kind === 'document' || source.kind === 'structured'
            ? selfAccepted
              ? t('sourceDetail.acceptedByYou')
              : t('sourceDetail.acceptedByColleague')
            : t('sourceDetail.verified')}
        </dd>
      </dl>
    </Panel>
  )
}

/** Case documents by id, so a source chip can name the report it came from. */
export const CaseDocumentsContext = createContext({})

export function SourceChip({ source, occurredAt, onOpen }) {
  if (!source) return null
  const date = occurredAt ? new Date(occurredAt).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) : ''
  const docs = useContext(CaseDocumentsContext)
  const doc = source.document_id ? docs[source.document_id] : null
  const name = doc ? documentLabel(doc) : t(`sourceDetail.chip.${source.kind}`)
  const label = date ? `${name} · ${date}` : name
  const icon = source.kind === 'document' ? 'description' : source.kind === 'doctor' ? 'person' : source.kind === 'structured' ? 'data_object' : 'science'
  return (
    <button type="button" className="ws-source-chip" onClick={onOpen} aria-label={t('sourceDetail.open')}>
      <Icon name={icon} className="ws-source-chip__icon" />
      <span className="ws-source-chip__text">{label}</span>
    </button>
  )
}