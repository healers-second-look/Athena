import { useEffect, useRef, useState } from 'react'
import { Panel } from '../../../components/Panel.jsx'
import { Button } from '../../../components/Button.jsx'
import { Alert } from '../../../components/Alert.jsx'
import { Spinner } from '../../../components/Spinner.jsx'
import { t } from '../../../i18n/index.js'
import { uploadCaseDocument } from '../../../data/useResource.js'

function formatBytes(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function ProcessingRow({ startedAt }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startedAt) / 1000))
    }, 1000)
    return () => clearInterval(id)
  }, [startedAt])
  return (
    <div className="ws-upload-processing">
      <Spinner label={t('review.upload.reading')} />
      <p>{t('review.upload.reading')}</p>
      <p className="ws-muted">{t('review.upload.readingHint')}</p>
      <p className="ws-muted">{t('review.upload.elapsed', { seconds: elapsed })}</p>
    </div>
  )
}

export function UploadPanel({
  open,
  onClose,
  caseId,
  onUploaded,
  onReviewNow,
  initialFiles,
}) {
  const [idents, setIdents] = useState('')
  const [vision, setVision] = useState('auto')
  const [advanced, setAdvanced] = useState(false)
  const [rows, setRows] = useState([])
  // Reports are read one at a time: local models share one machine, and running
  // several extractions at once made them time out or skip the vision pass.
  const queueRef = useRef(Promise.resolve())

  useEffect(() => {
    if (open && initialFiles?.length) {
      enqueue(initialFiles)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialFiles])

  const updateRow = (id, patch) => {
    setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)))
  }

  const processFile = async (file, rowId) => {
    updateRow(rowId, { phase: 'uploading', processingStartedAt: Date.now() })
    try {
      updateRow(rowId, { phase: 'processing', processingStartedAt: Date.now() })
      const doc = await uploadCaseDocument(caseId, file, {
        known_identifiers: idents.trim() || undefined,
        vision: advanced ? vision : 'auto',
      })
      updateRow(rowId, { phase: 'done', result: doc })
      onUploaded?.(doc)
    } catch (err) {
      const status = err?.status
      if (status === 413) {
        updateRow(rowId, { phase: 'error', error: t('review.upload.tooLarge') })
      } else if (status === 415) {
        updateRow(rowId, { phase: 'error', error: t('review.upload.unsupported') })
      } else {
        updateRow(rowId, { phase: 'error', error: err?.message || t('review.upload.failed') })
      }
    }
  }

  const enqueue = (files) => {
    const next = [...files].map((file) => ({
      id: `${file.name}-${file.size}-${Date.now()}-${Math.random()}`,
      file,
      phase: 'queued',
    }))
    setRows((prev) => [...prev, ...next])
    for (const row of next) {
      queueRef.current = queueRef.current.then(() => processFile(row.file, row.id))
    }
  }

  const onDrop = (e) => {
    e.preventDefault()
    if (e.dataTransfer?.files?.length) enqueue([...e.dataTransfer.files])
  }

  const onPick = (e) => {
    if (e.target.files?.length) enqueue([...e.target.files])
    e.target.value = ''
  }

  const redactionSummary = (doc) => {
    const counts = doc.redaction_counts || {}
    const total = Object.values(counts).reduce((a, b) => a + (Number(b) || 0), 0)
    if (!total) return null
    const kinds = Object.keys(counts)
      .filter((k) => counts[k] > 0)
      .map((k) => t(`review.upload.idKind.${k}`) !== `review.upload.idKind.${k}` ? t(`review.upload.idKind.${k}`) : k.toLowerCase())
      .join(', ')
    return total === 1
      ? t('review.upload.redactedOne', { kinds })
      : t('review.upload.redactedMany', { count: total, kinds })
  }

  const resultSummary = (doc) => {
    const pending = doc.proposal_counts?.pending || 0
    const conflicts = doc.conflicts || 0
    const facts =
      pending === 1
        ? t('review.upload.resultOne')
        : t('review.upload.resultMany', { facts: pending })
    return conflicts > 0
      ? `${facts} · ${t('review.upload.resultConflicts', { conflicts })}`
      : facts
  }

  return (
    <Panel open={open} onClose={onClose} title={t('review.upload.title')}>
      <p className="ws-muted">{t('review.upload.hintTypes')}</p>
      <label className="ws-field">
        <span className="ws-label">{t('review.upload.knownIdLabel')}</span>
        <textarea
          rows={3}
          value={idents}
          onChange={(e) => setIdents(e.target.value)}
          placeholder={t('review.upload.knownIdPlaceholder')}
        />
        <span className="ws-helper">{t('review.upload.knownIdHelper')}</span>
      </label>
      <button type="button" className="ws-btn ws-btn--ghost ws-btn--sm" onClick={() => setAdvanced((v) => !v)}>
        {t('review.upload.advanced')}
      </button>
      {advanced ? (
        <label className="ws-field">
          <span className="ws-label">{t('review.upload.vision')}</span>
          <select value={vision} onChange={(e) => setVision(e.target.value)}>
            <option value="auto">{t('review.upload.visionAuto')}</option>
            <option value="always">{t('review.upload.visionAlways')}</option>
            <option value="never">{t('review.upload.visionNever')}</option>
          </select>
        </label>
      ) : null}
      <div className="ws-upload-drop" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
        <p>{t('review.upload.drop')}</p>
        <label className="ws-btn ws-btn--secondary">
          {t('review.upload.pick')}
          <input type="file" multiple hidden onChange={onPick} />
        </label>
      </div>
      <ul className="ws-upload-rows">
        {rows.map((row) => (
          <li key={row.id} className="ws-upload-row">
            <div className="ws-upload-row__name">{row.file.name}</div>
            <div className="ws-muted">{formatBytes(row.file.size)}</div>
            {row.phase === 'queued' ? (
              <p className="ws-muted">{t('review.upload.queued')}</p>
            ) : null}
            {row.phase === 'uploading' || row.phase === 'processing' ? (
              <ProcessingRow startedAt={row.processingStartedAt || Date.now()} />
            ) : null}
            {row.error ? <Alert level="caution">{row.error}</Alert> : null}
            {row.result?.status === 'blocked' ? (
              <Alert level="warning">{t('review.upload.blocked')}</Alert>
            ) : null}
            {row.result?.status === 'failed' ? (
              <Alert level="caution">{row.result.status_detail || t('review.upload.failed')}</Alert>
            ) : null}
            {row.result?.status === 'processed' ? (
              <div className="ws-upload-result">
                <p>{resultSummary(row.result)}</p>
                {redactionSummary(row.result) ? (
                  <p className="ws-muted ws-upload-result__redacted">{redactionSummary(row.result)}</p>
                ) : null}
                {String(row.result.status_detail || '').startsWith('model_unavailable') ? (
                  <Alert level="advisory">{t('review.upload.partialModel')}</Alert>
                ) : null}
                <Button variant="primary" size="sm" onClick={() => onReviewNow?.()}>
                  {t('review.upload.reviewNow')}
                </Button>
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </Panel>
  )
}
