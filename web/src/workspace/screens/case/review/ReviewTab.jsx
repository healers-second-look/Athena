import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '../../../components/Button.jsx'
import { FilterChips } from '../../../components/Chip.jsx'
import { ProgressStrip } from '../../../components/ProgressStrip.jsx'
import { SplitPane } from '../../../components/SplitPane.jsx'
import { Panel } from '../../../components/Panel.jsx'
import { Dialog } from '../../../components/Dialog.jsx'
import { StickyActionBar } from '../../../components/StickyActionBar.jsx'
import { Icon } from '../../../components/Icon.jsx'
import { useMediaQuery } from '../../../hooks/useMediaQuery.js'
import { useToast } from '../../../components/Toast.jsx'
import { t } from '../../../i18n/index.js'
import {
  acceptProposal,
  bulkAcceptProposals,
  rejectProposal,
  useCase,
  useDocument,
  useDocuments,
  useProposals,
} from '../../../data/useResource.js'
import { ValidationError } from '../../../api/errors.js'
import { useCaseUpload } from '../CaseUploadContext.jsx'
import { SourceViewer } from './SourceViewer.jsx'
import { EditProposalPanel } from './EditProposalPanel.jsx'
import { ProposalCard } from './ProposalCard.jsx'
import { ConflictComparePanel } from './ConflictComparePanel.jsx'
import { MissingDateDialog } from './MissingDateDialog.jsx'
import {
  filterCounts,
  filterQueue,
  groupProposals,
  isBulkReady,
  isLowRisk,
  isPending,
  isReviewed,
  documentLabel,
  proposalHeadline,
} from './reviewUtils.js'
import { useDelayedCommit } from './useDelayedCommit.js'
import { CorrectionFlow } from '../../../correction/CorrectionFlow.jsx'

function groupHeaderLabel(doc, items) {
  const date = doc?.created_at
    ? new Date(doc.created_at).toLocaleDateString(undefined, { dateStyle: 'medium' })
    : ''
  const pending = items.filter((p) => isPending(p.status)).length
  return `${documentLabel(doc)}${date ? ` · ${date}` : ''} — ${pending}`
}

export function ReviewTab({ caseId }) {
  const desktop = useMediaQuery('(min-width: 1100px)')
  const phone = useMediaQuery('(max-width: 900px)')
  const { openUpload } = useCaseUpload()
  const { data: caseSummary } = useCase(caseId)
  const { data: proposals, revalidate: refreshProposals } = useProposals(caseId)
  const { data: documents, revalidate: refreshDocs } = useDocuments(caseId)
  const [filter, setFilter] = useState('all')
  const [selectedId, setSelectedId] = useState(null)
  const [sourceViewed, setSourceViewed] = useState(() => new Set())
  const [editProposal, setEditProposal] = useState(null)
  const [sourcePanel, setSourcePanel] = useState(false)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [compareAnchor, setCompareAnchor] = useState(null)
  const [confirmKeep, setConfirmKeep] = useState(null)
  const [dateDialogJob, setDateDialogJob] = useState(null)
  const [hiddenIds, setHiddenIds] = useState(new Set())
  const [dupOpen, setDupOpen] = useState(new Set())
  const { undoable, toast } = useToast()
  const live = useRef(null)

  useEffect(() => {
    const fn = (e) => {
      if (e.detail?.caseId !== caseId) return
      refreshProposals({ force: true })
      refreshDocs({ force: true })
    }
    window.addEventListener('ws-case-intake-refresh', fn)
    return () => window.removeEventListener('ws-case-intake-refresh', fn)
  }, [caseId, refreshProposals, refreshDocs])

  const docsById = useMemo(() => {
    const m = {}
    for (const d of documents || []) m[d.id] = d
    return m
  }, [documents])

  const visible = useMemo(
    () => (proposals || []).filter((p) => !hiddenIds.has(p.id)),
    [proposals, hiddenIds],
  )

  const filtered = useMemo(() => filterQueue(visible, filter), [visible, filter])
  const counts = useMemo(() => filterCounts(visible), [visible])
  const reviewed = counts.done
  const total = (proposals || []).filter((p) => isPending(p.status) || isReviewed(p.status)).length

  const grouped = useMemo(() => groupProposals(filtered, docsById), [filtered, docsById])
  const selected = visible.find((p) => p.id === selectedId) || filtered[0]
  const { data: docDetail } = useDocument(selected?.document_id)
  const selectedDoc = docDetail || (selected ? docsById[selected.document_id] : null)

  const readyBulk = useMemo(() => visible.filter((p) => isBulkReady(p)), [visible])

  const commitAccept = useCallback(
    async (job) => {
      try {
        await acceptProposal(job.id, job.occurredAt ? { occurred_at: job.occurredAt } : {})
        setHiddenIds((s) => new Set(s).add(job.id))
        await refreshProposals({ force: true })
        live.current && (live.current.textContent = job.announce)
      } catch (err) {
        const detail = String(err?.detail?.detail || err?.message || '')
        if (err instanceof ValidationError && detail.toLowerCase().includes('clinical date')) {
          setDateDialogJob(job)
          return
        }
        throw err
      }
    },
    [refreshProposals],
  )

  const commitReject = useCallback(
    async (job) => {
      await rejectProposal(job.id, {})
      setHiddenIds((s) => new Set(s).add(job.id))
      await refreshProposals({ force: true })
      live.current && (live.current.textContent = job.announce)
    },
    [refreshProposals],
  )

  const acceptDelay = useDelayedCommit({
    onCommit: commitAccept,
    onUndo: (job) => setHiddenIds((s) => { const n = new Set(s); n.delete(job.id); return n }),
    onFail: () => {
      setHiddenIds((s) => { const n = new Set(s); return n })
      toast(t('review.failedCommit'), { level: 'warning' })
    },
  })

  const rejectDelay = useDelayedCommit({
    onCommit: commitReject,
    onUndo: (job) => setHiddenIds((s) => { const n = new Set(s); n.delete(job.id); return n }),
    onFail: () => toast(t('review.failedCommit'), { level: 'warning' }),
  })

  const scheduleAccept = (proposal, { alsoReject = [] } = {}) => {
    const job = {
      id: proposal.id,
      announce: t('review.announced.accept', { headline: proposalHeadline(proposal) }),
      toastMessage: t('review.toast.accepted', { headline: proposalHeadline(proposal) }),
    }
    setHiddenIds((s) => new Set(s).add(proposal.id))
    acceptDelay.schedule(job, (opts) => undoable(opts.message, opts.undo, { durationMs: 5000 }))
    for (const rid of alsoReject) {
      const rj = {
        id: rid,
        announce: t('review.announced.reject', { headline: '' }),
        toastMessage: t('review.toast.rejected', { headline: '' }),
      }
      setHiddenIds((s) => new Set(s).add(rid))
      rejectDelay.schedule(rj, (opts) => undoable(opts.message, opts.undo, { durationMs: 5000 }))
    }
    advanceAfter(proposal.id)
  }

  const queueReject = (proposal) => {
    const job = {
      id: proposal.id,
      announce: t('review.announced.reject', { headline: proposalHeadline(proposal) }),
      toastMessage: t('review.toast.rejected', { headline: proposalHeadline(proposal) }),
    }
    setHiddenIds((s) => new Set(s).add(proposal.id))
    rejectDelay.schedule(job, (opts) => undoable(opts.message, opts.undo, { durationMs: 5000 }))
    advanceAfter(proposal.id)
  }

  const handleAccept = (proposal) => {
    // A fact with no clinical date can't be saved without one: ask first,
    // instead of failing after the undo window.
    if (!proposal.occurred_on) {
      setDateDialogJob({
        id: proposal.id,
        announce: t('review.announced.accept', { headline: proposalHeadline(proposal) }),
        toastMessage: t('review.toast.accepted', { headline: proposalHeadline(proposal) }),
      })
      return
    }
    scheduleAccept(proposal)
  }

  const handleReject = (proposal) => {
    queueReject(proposal)
  }

  const advanceAfter = (id) => {
    const idx = filtered.findIndex((p) => p.id === id)
    const next = filtered[idx + 1] || filtered[idx - 1]
    setSelectedId(next?.id || null)
  }

  const markSourceViewed = useCallback(() => {
    if (!selected?.id) return
    setSourceViewed((s) => new Set(s).add(selected.id))
  }, [selected?.id])

  useEffect(() => {
    if (!selectedId && filtered[0]) setSelectedId(filtered[0].id)
  }, [filtered, selectedId])

  useEffect(() => {
    const onKey = (e) => {
      if (!filtered.length) return
      const idx = filtered.findIndex((p) => p.id === selectedId)
      if (e.key === 'j' || e.key === 'J') setSelectedId(filtered[Math.min(filtered.length - 1, idx + 1)]?.id)
      if (e.key === 'k' || e.key === 'K') setSelectedId(filtered[Math.max(0, idx - 1)]?.id)
      const sel = filtered[idx]
      if (e.key === 'e' || e.key === 'E') setEditProposal(sel)
      if ((e.key === 'r' || e.key === 'R') && sel) handleReject(sel)
      if (e.key === 'a' || e.key === 'A') {
        if (sel && !isLowRisk(sel)) return
        if (sel) handleAccept(sel, true)
      }
      if (e.key === 'Enter' && phone) setSourcePanel(true)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const filterOptions = [
    { id: 'all', label: t('review.filter.all'), count: counts.all },
    { id: 'needs', label: t('review.filter.needs'), count: counts.needs },
    { id: 'conflicts', label: t('review.filter.conflicts'), count: counts.conflicts },
    { id: 'ready', label: t('review.filter.ready'), count: counts.ready },
    { id: 'done', label: t('review.filter.done'), count: counts.done },
  ]

  const flatItems = (group) => [...group.byType.values()].flat()

  const queue = (
    <div className="ws-review-queue">
      <ProgressStrip done={reviewed} total={Math.max(total, reviewed)} />
      <FilterChips options={filterOptions} value={filter} onChange={setFilter} />
      <Button variant="primary" onClick={openUpload}>
        {t('review.upload.open')}
      </Button>
      <div ref={live} className="ws-sr-live" aria-live="polite" />
      <h2 className="ws-sr-only">{t('review.queueLabel')}</h2>
      <div className="ws-proposal-list" role="listbox">
        {grouped.map((group) => (
          <section key={group.documentId} className="ws-proposal-group">
            <header className="ws-proposal-group__head">
              <Icon name="description" />
              <span>{groupHeaderLabel(group.doc, flatItems(group))}</span>
            </header>
            {[...group.byType.entries()].map(([type, items]) => (
              <div key={type} className="ws-proposal-type">
                <h4 className="ws-proposal-type__title">{t(`eventType.${type}`, type)}</h4>
                {items.map((p) => (
                  <ProposalCard
                    key={p.id}
                    caseId={caseId}
                    proposal={p}
                    selected={p.id === selectedId}
                    sourceViewed={sourceViewed.has(p.id)}
                    onSelect={(row) => {
                      setSelectedId(row.id)
                      if (phone) setSourcePanel(true)
                    }}
                    onAccept={handleAccept}
                    onEdit={setEditProposal}
                    onReject={handleReject}
                    onCompare={setCompareAnchor}
                  />
                ))}
              </div>
            ))}
            {group.duplicates.length ? (
              <button
                type="button"
                className="ws-dup-toggle"
                onClick={() =>
                  setDupOpen((s) => {
                    const n = new Set(s)
                    const key = group.doc?.id
                    if (n.has(key)) n.delete(key)
                    else n.add(key)
                    return n
                  })
                }
              >
                {dupOpen.has(group.doc?.id)
                  ? t('review.duplicatesExpanded', { count: group.duplicates.length })
                  : t('review.duplicatesHidden', { count: group.duplicates.length })}
              </button>
            ) : null}
          </section>
        ))}
      </div>
      <StickyActionBar
        visible={filter === 'ready' && readyBulk.length > 0}
        count={readyBulk.length}
        messageKey="review.bulk.bar"
        actionKey="button.confirm"
        onAction={() => setBulkOpen(true)}
      />
    </div>
  )

  const viewer =
    selected && selectedDoc ? (
      <SourceViewer document={selectedDoc} proposal={selected} onSourceViewed={markSourceViewed} />
    ) : (
      <p className="ws-muted">{t('review.selectCard')}</p>
    )

  const allProposals = proposals || []

  return (
    <div className="ws-review-tab">
      {desktop ? (
        <SplitPane left={queue} right={viewer} storageKey="ws-review-split" />
      ) : (
        <>
          {queue}
          <Panel open={sourcePanel} onClose={() => setSourcePanel(false)} title={t('review.source.title')}>
            {viewer}
          </Panel>
        </>
      )}
      <EditProposalPanel
        open={Boolean(editProposal)}
        proposal={editProposal}
        onClose={() => setEditProposal(null)}
        onSaved={() => refreshProposals({ force: true })}
      />
      <Dialog
        open={bulkOpen}
        title={t('review.bulk.title', { count: readyBulk.length })}
        body={readyBulk.map((p) => proposalHeadline(p)).join(' · ')}
        confirmLabel={t('review.bulk.confirm')}
        onConfirm={async () => {
          const res = await bulkAcceptProposals(
            caseId,
            readyBulk.map((p) => p.id),
          )
          toast(
            t('review.bulk.done', {
              accepted: res.accepted?.length || 0,
              skipped: Object.keys(res.skipped || {}).length,
            }),
          )
          setBulkOpen(false)
          refreshProposals({ force: true })
        }}
        onCancel={() => setBulkOpen(false)}
      />
      <MissingDateDialog
        open={Boolean(dateDialogJob)}
        onCancel={() => setDateDialogJob(null)}
        onConfirm={(isoDate) => {
          const job = { ...dateDialogJob, occurredAt: `${isoDate}T12:00:00Z` }
          setDateDialogJob(null)
          commitAccept(job).catch(() => toast(t('review.failedCommit'), { level: 'warning' }))
        }}
      />
      <ConflictComparePanel
        open={Boolean(compareAnchor)}
        onClose={() => setCompareAnchor(null)}
        anchor={compareAnchor}
        proposals={allProposals}
        docsById={docsById}
        caseSummary={caseSummary}
        confirmOpen={Boolean(confirmKeep)}
        onKeepThis={(target, { rejectOthers = [] } = {}) => {
          setConfirmKeep({ accept: target.id, reject: rejectOthers })
        }}
        onKeepRecord={(anchor) => {
          setConfirmKeep({ reject: [anchor.id] })
        }}
        onReplaceRecord={(anchor) => {
          setConfirmKeep({ accept: anchor.id, replace: true })
        }}
        onConfirmKeep={() => {
          if (confirmKeep?.accept) {
            const peerIds = (compareAnchor?.conflict?.with || [])
              .map((r) => r.split(':', 2)[1])
              .filter((id) => id && id !== confirmKeep.accept)
            scheduleAccept(
              allProposals.find((p) => p.id === confirmKeep.accept),
              { alsoReject: [...new Set([...peerIds, ...(confirmKeep.reject || [])])] },
            )
          } else if (confirmKeep?.reject?.length) {
            for (const id of confirmKeep.reject) handleReject(allProposals.find((p) => p.id === id))
          }
          setConfirmKeep(null)
          setCompareAnchor(null)
        }}
        onCancelConfirm={() => setConfirmKeep(null)}
      />
      <CorrectionFlow
        caseId={caseId}
        filteredProposals={filtered}
        selectedId={selectedId}
        proposals={visible}
        expanded
        onApplied={() => {
          refreshProposals({ force: true })
          refreshDocs({ force: true })
        }}
      />
    </div>
  )
}