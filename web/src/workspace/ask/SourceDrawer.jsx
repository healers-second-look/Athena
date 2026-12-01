import { Panel } from '../components/Panel.jsx'
import { Badge } from '../components/Badge.jsx'
import { t } from '../i18n/index.js'

function tagRow(label, value) {
  if (!value) return null
  return (
    <div className="ws-ask-source__tag">
      <span className="ws-muted">{label}</span>
      <span>{value}</span>
    </div>
  )
}

export function SourceDrawer({ open, onClose, sourceId, source, citationIndex }) {
  if (!open || !source) return null
  const kindKey = `ask.source.kind.${source.kind || 'evidence_item'}`
  const kindLabel = t(kindKey)
  const title = source.title || sourceId
  return (
    <Panel open={open} onClose={onClose} title={title}>
      <div className="ws-ask-source">
        <div className="ws-ask-source__meta">
          <Badge className="ws-badge--neutral">{kindLabel}</Badge>
          {source.evidence_level ? (
            <Badge className="ws-badge--documented">{source.evidence_level}</Badge>
          ) : null}
        </div>
        {source.summary ? <p className="ws-ask-source__summary">{source.summary}</p> : null}
        {tagRow(t('ask.source.gene'), source.gene)}
        {tagRow(t('ask.source.variant'), source.variant)}
        {tagRow(t('ask.source.drug'), source.drug)}
        {tagRow(t('ask.source.disease'), source.disease)}
        {source.citation_url ? (
          <p>
            <a href={source.citation_url} target="_blank" rel="noopener noreferrer" className="ws-link">
              {t('ask.source.openCitation')}
            </a>
          </p>
        ) : null}
        {source.found_by ? <p className="ws-muted ws-ask-source__tool">{t('ask.source.foundBy', { tool: source.found_by })}</p> : null}
        {citationIndex != null ? (
          <p className="ws-muted ws-ask-source__ref">{t('ask.source.ref', { n: citationIndex })}</p>
        ) : null}
      </div>
    </Panel>
  )
}
