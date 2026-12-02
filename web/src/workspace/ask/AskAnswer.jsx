import { useState } from 'react'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'
import { droppedReasonLabel, refusalMessage } from './askUtils.js'
import { SourceDrawer } from './SourceDrawer.jsx'

function CitationChip({ index, sourceId, title, onOpen }) {
  return (
    <button
      type="button"
      className="ws-ask-cite"
      onClick={onOpen}
      aria-label={t('ask.cite.aria', { n: index, title: title || sourceId })}
    >
      [{index}]
    </button>
  )
}

function ClaimBlock({ claim, sources }) {
  const [drawer, setDrawer] = useState(null)
  const ids = claim.source_ids || []
  return (
    <p className="ws-ask-claim">
      <span>{claim.text}</span>
      {ids.map((sid, i) => (
        <CitationChip
          key={sid}
          index={i + 1}
          sourceId={sid}
          title={sources?.[sid]?.title}
          onOpen={() => setDrawer({ sid, index: i + 1 })}
        />
      ))}
      <SourceDrawer
        open={Boolean(drawer)}
        onClose={() => setDrawer(null)}
        sourceId={drawer?.sid}
        citationIndex={drawer?.index}
        source={drawer ? sources?.[drawer.sid] : null}
      />
    </p>
  )
}

function RemovedFooter({ claims, dropped, droppedCount }) {
  const [open, setOpen] = useState(false)
  const removed = dropped?.length || droppedCount || 0
  if (!claims?.length && !removed && !dropped?.length) return null
  const shown = claims?.length || 0
  return (
    <footer className="ws-ask-removed">
      <p className="ws-muted">
        {t(shown === 1 ? 'ask.footer.summaryOne' : 'ask.footer.summary', { shown, removed })}
      </p>
      {dropped?.length ? (
        <Button variant="ghost" className="ws-btn--sm" onClick={() => setOpen((v) => !v)}>
          {open ? t('ask.footer.hideRemoved') : t('ask.footer.showRemoved')}
        </Button>
      ) : null}
      {open && dropped?.length ? (
        <ul className="ws-ask-removed__list">
          {dropped.map((d, i) => (
            <li key={`${d.reason}-${i}`}>
              <span className="ws-ask-removed__label">{t('ask.footer.removedLabel')}</span>
              {d.text ? <span className="ws-ask-removed__text">{d.text}</span> : null}
              <span className="ws-muted"> — {droppedReasonLabel(d.reason)}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </footer>
  )
}

export function AskAnswer({ turn, onRephrase, traceId }) {
  const [detailsOpen, setDetailsOpen] = useState(false)
  if (!turn) return null
  if (turn.refusal) {
    return (
      <div className="ws-ask-answer">
        <Alert level="info">
          <p>{refusalMessage(turn.refusal)}</p>
          <Button variant="secondary" onClick={onRephrase}>
            {t('ask.rephrase')}
          </Button>
        </Alert>
        {traceId ? (
          <details className="ws-ask-details" open={detailsOpen}>
            <summary onClick={() => setDetailsOpen((v) => !v)}>{t('ask.details')}</summary>
            <code>{traceId}</code>
          </details>
        ) : null}
      </div>
    )
  }
  const claims = turn.claims || []
  const sources = turn.sources || {}
  return (
    <div className="ws-ask-answer">
      {claims.map((c, i) => (
        <ClaimBlock key={`${c.text}-${i}`} claim={c} sources={sources} />
      ))}
      <RemovedFooter claims={claims} dropped={turn.dropped} droppedCount={turn.dropped_count} />
      {traceId ? (
        <details className="ws-ask-details">
          <summary>{t('ask.details')}</summary>
          <code>{traceId}</code>
        </details>
      ) : null}
    </div>
  )
}