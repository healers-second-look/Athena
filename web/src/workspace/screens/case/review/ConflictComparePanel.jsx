import { useMemo } from 'react'
import { Panel } from '../../../components/Panel.jsx'
import { Button } from '../../../components/Button.jsx'
import { Dialog } from '../../../components/Dialog.jsx'
import { Card } from '../../../components/Card.jsx'
import { t } from '../../../i18n/index.js'
import {
  cardShowsVerified,
  documentLabel,
  proposalHeadline,
  provenanceLabel,
} from './reviewUtils.js'

function parseConflictRef(ref) {
  if (!ref || typeof ref !== 'string') return null
  const [kind, id] = ref.split(':', 2)
  return { kind, id }
}

function eventSnapshot(summary, eventId) {
  const timeline = summary?.timeline || []
  const hit = timeline.find((e) => e.event_id === eventId || e.id === eventId)
  if (hit) {
    return {
      headline: hit.summary || hit.event_type,
      date: hit.occurred_at || hit.occurred_on,
      payload: hit.payload,
    }
  }
  const cs = summary?.current_state || {}
  for (const bucket of ['alterations', 'biomarkers', 'labs', 'treatments']) {
    for (const row of cs[bucket] || []) {
      if (row.event_id === eventId) {
        return {
          headline: JSON.stringify(row).slice(0, 120),
          date: row.occurred_at,
          payload: row,
        }
      }
    }
  }
  return { headline: eventId, date: null, payload: null }
}

export function ConflictComparePanel({
  docsById = {},
  open,
  onClose,
  anchor,
  proposals,
  caseSummary,
  onKeepThis,
  onKeepRecord,
  onReplaceRecord,
  confirmOpen,
  onConfirmKeep,
  onCancelConfirm,
}) {
  const peers = useMemo(() => {
    const withRefs = anchor?.conflict?.with || []
    const proposalPeers = []
    const eventPeers = []
    for (const ref of withRefs) {
      const parsed = parseConflictRef(ref)
      if (!parsed) continue
      if (parsed.kind === 'proposal') {
        const p = proposals.find((x) => x.id === parsed.id)
        if (p) proposalPeers.push(p)
      }
      if (parsed.kind === 'event') {
        eventPeers.push({ ref, ...eventSnapshot(caseSummary, parsed.id) })
      }
    }
    return { proposalPeers, eventPeers }
  }, [anchor, proposals, caseSummary])

  if (!anchor) return null

  return (
  <>
    <Panel open={open} onClose={onClose} title={t('review.compare.title')}>
      <p className="ws-muted">{t('review.compare.body')}</p>
      <div className="ws-compare-grid">
        <CompareColumn
          headline={t('review.compare.thisProposal')}
          source={documentLabel(docsById[anchor.document_id])}
          proposal={anchor}
          primary
          onKeep={() =>
            onKeepThis(anchor, {
              rejectOthers: peers.proposalPeers.map((p) => p.id),
            })
          }
        />
        {peers.proposalPeers.map((p) => (
          <CompareColumn
            key={p.id}
            headline={t('review.compare.otherProposal')}
            source={documentLabel(docsById[p.document_id])}
            proposal={p}
            onKeep={() => onKeepThis(p, { rejectOthers: [anchor.id] })}
          />
        ))}
        {peers.eventPeers.map((ev) => (
          <Card key={ev.ref} className="ws-compare-col">
            <h3>{t('review.compare.alreadyInRecord')}</h3>
            <p className="ws-compare-col__value">{ev.headline}</p>
            {ev.date ? <p className="ws-muted">{t('review.card.date', { date: ev.date })}</p> : null}
            <p className="ws-muted">{t('review.compare.historyKept')}</p>
            <div className="ws-compare-col__actions">
              <Button variant="secondary" onClick={() => onKeepRecord(anchor)}>
                {t('review.compare.keepRecord')}
              </Button>
              <Button variant="primary" onClick={() => onReplaceRecord(anchor)}>
                {t('review.compare.replaceRecord')}
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </Panel>
    <Dialog
      open={confirmOpen}
      title={t('review.compare.confirmTitle')}
      body={t('review.compare.confirmBody')}
      confirmLabel={t('review.compare.confirmKeep')}
      onConfirm={onConfirmKeep}
      onCancel={onCancelConfirm}
    />
  </>
  )
}

function CompareColumn({ proposal, headline, source, onKeep, primary = false }) {
  return (
    <Card className={`ws-compare-col ${primary ? 'ws-compare-col--primary' : ''}`}>
      <h3>{headline}</h3>
      {source ? <p className="ws-compare-col__source">{source}</p> : null}
      <p className="ws-compare-col__value">{proposalHeadline(proposal)}</p>
      <p className="ws-muted">{provenanceLabel(proposal)}</p>
      <p className="ws-muted">
        {cardShowsVerified(proposal) ? t('review.card.verified') : t('review.card.unverified')}
      </p>
      <p className="ws-muted">
        {proposal.occurred_on
          ? t('review.card.date', { date: proposal.occurred_on })
          : t('review.card.noDate')}
      </p>
      <Button variant="primary" className="ws-compare-col__keep" onClick={onKeep}>
        {t('review.compare.keepThis')}
      </Button>
    </Card>
  )
}