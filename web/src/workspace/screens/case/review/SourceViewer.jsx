import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Tabs } from '../../../components/Tabs.jsx'
import { Alert } from '../../../components/Alert.jsx'
import { Button } from '../../../components/Button.jsx'
import { Spinner } from '../../../components/Spinner.jsx'
import { t } from '../../../i18n/index.js'
import { http } from '../../../api/http.js'
import { documentPageUrl } from '../../../data/useResource.js'
import { isStructuredSource, scaleEvidenceBox } from './reviewUtils.js'

const REDACT = /\[([A-Z_]+)\]/g

// Only verified quotes are highlighted: an unverified span is the model's claim,
// not evidence. Several fields often share one quote, so overlapping ranges are
// merged — otherwise the same sentence would be rendered twice.
export function renderDeidText(text, spans) {
  if (!text) return null
  const raw = []
  for (const span of spans || []) {
    if (span?.verified !== true || span?.start == null || span?.end == null) continue
    const start = Math.max(0, Math.min(span.start, text.length))
    const end = Math.max(start, Math.min(span.end, text.length))
    if (end > start) raw.push([start, end])
  }
  raw.sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const highlights = []
  for (const [start, end] of raw) {
    const last = highlights[highlights.length - 1]
    if (last && start <= last[1]) last[1] = Math.max(last[1], end)
    else highlights.push([start, end])
  }
  const parts = []
  let cursor = 0
  for (const [start, end] of highlights) {
    if (start > cursor) parts.push({ type: 'text', value: text.slice(cursor, start) })
    parts.push({ type: 'mark', value: text.slice(start, end) })
    cursor = end
  }
  if (cursor < text.length) parts.push({ type: 'text', value: text.slice(cursor) })
  return parts
}

function RedactionPills({ chunk }) {
  const bits = []
  let last = 0
  for (const match of chunk.matchAll(REDACT)) {
    const idx = match.index ?? 0
    if (idx > last) bits.push(chunk.slice(last, idx))
    bits.push(
      <span key={`${idx}-${match[1]}`} className="ws-redact-pill">
        {match[0]}
      </span>,
    )
    last = idx + match[0].length
  }
  if (last < chunk.length) bits.push(chunk.slice(last))
  return bits
}

function TextSource({ doc, proposal, onViewed }) {
  const text = doc?.deid_text || ''
  const spans = Object.values(proposal?.evidence_spans || {}).filter((s) => s.start != null)
  const parts = useMemo(() => renderDeidText(text, spans), [text, spans])
  const markRef = useRef(null)
  const seen = useRef(false)

  useEffect(() => {
    const id = setTimeout(() => {
      if (!seen.current) {
        seen.current = true
        onViewed?.()
      }
    }, 1000)
    return () => clearTimeout(id)
  }, [onViewed, proposal?.id])

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [proposal?.id])

  const structured = isStructuredSource(proposal)
  const refSpan = Object.values(proposal?.evidence_spans || {}).find((s) => s.ref)
  if (structured || (!text && refSpan)) {
    const payload = proposal?.payload || {}
    return (
      <CardRef className="ws-structured-record">
        <h3>{t('review.source.structuredTitle')}</h3>
        <dl className="ws-structured-record__meta">
          <div>
            <dt>{t('review.source.structuredKind')}</dt>
            <dd>{doc?.kind || doc?.document_type}</dd>
          </div>
          {refSpan?.ref ? (
            <div>
              <dt>{t('review.source.structuredRef')}</dt>
              <dd>{refSpan.ref}</dd>
            </div>
          ) : null}
        </dl>
        <h4>{t('review.source.structuredValues')}</h4>
        <ul className="ws-structured-record__values">
          {Object.entries(payload).map(([k, v]) => (
            <li key={k}>
              <span className="ws-muted">{k}</span>: {String(v)}
            </li>
          ))}
        </ul>
      </CardRef>
    )
  }

  if (!text) {
    return <p className="ws-muted">{t('review.source.noText')}</p>
  }

  return (
    <pre className="ws-deid-text">
      {parts?.map((part, idx) =>
        part.type === 'mark' ? (
          <mark key={idx} className="ws-deid-highlight" ref={idx === 0 ? markRef : undefined}>
            <RedactionPills chunk={part.value} />
          </mark>
        ) : (
          <span key={idx}>
            <RedactionPills chunk={part.value} />
          </span>
        ),
      )}
    </pre>
  )
}

function CardRef({ children, className = '' }) {
  return <div className={`ws-source-ref-card ${className}`}>{children}</div>
}

function PageSource({ doc, proposal, onViewed }) {
  const spans = Object.values(proposal?.evidence_spans || {})
  const page = spans.find((s) => s.page != null)?.page ?? 1
  const [meta, setMeta] = useState(null)
  const [loading, setLoading] = useState(true)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const drag = useRef(null)
  const imgWrap = useRef(null)
  const canvasRef = useRef(null)
  const seen = useRef(false)

  // Fit = the whole page width inside the pane (never enlarged past natural size).
  const fitZoom = useCallback(() => {
    const width = canvasRef.current?.clientWidth
    if (!width || !meta?.width) return 1
    return Math.min(1, Math.max(0.2, (width - 16) / meta.width))
  }, [meta])

  useEffect(() => {
    if (loading || !meta?.width) return
    setZoom(fitZoom())
    setPan({ x: 0, y: 0 })
  }, [loading, meta, fitZoom])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    http
      .get(`/api/documents/${doc.id}/pages`)
      .then((res) => {
        if (!cancelled) setMeta(res.items?.find((p) => p.page_number === page) || res.items?.[0])
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [doc.id, page])

  useEffect(() => {
    const id = setTimeout(() => {
      if (!seen.current) {
        seen.current = true
        onViewed?.()
      }
    }, 1000)
    return () => clearTimeout(id)
  }, [onViewed, proposal?.id])

  const onWheel = (e) => {
    if (!e.ctrlKey && !e.metaKey) return
    e.preventDefault()
    const delta = e.deltaY > 0 ? -0.1 : 0.1
    setZoom((z) => Math.min(4, Math.max(0.2, z + delta)))
  }

  if (loading) return <Spinner label={t('review.source.loadingPage')} />
  if (!meta?.available) {
    return <Alert level="info">{t('review.source.pageRefused')}</Alert>
  }

  const boxes = spans
    .filter((s) => s.box)
    .map((s) => scaleEvidenceBox(s.box, meta.coord_scale, meta.width * zoom, meta.width))

  return (
    <div className="ws-page-viewer">
      <div className="ws-page-viewer__toolbar">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            setZoom(fitZoom())
            setPan({ x: 0, y: 0 })
          }}
        >
          {t('review.source.fit')}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setZoom((z) => Math.min(4, z + 0.25))}>
          +
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setZoom((z) => Math.max(0.2, z - 0.25))}>
          −
        </Button>
      </div>
      <div
        className="ws-page-viewer__canvas"
        ref={canvasRef}
        onWheel={onWheel}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX - pan.x, y: e.clientY - pan.y }
        }}
        onPointerMove={(e) => {
          if (!drag.current) return
          setPan({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y })
        }}
        onPointerUp={() => {
          drag.current = null
        }}
      >
        <div
          className="ws-page-viewer__inner"
          ref={imgWrap}
          style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}
        >
          <img
            src={documentPageUrl(doc.id, page)}
            alt={t('review.source.pageAlt', { page })}
            width={meta.width}
            height={meta.height}
            draggable={false}
          />
          {boxes.map((box, i) =>
            box ? (
              <div
                key={i}
                className="ws-evidence-box"
                style={{
                  left: box.left,
                  top: box.top,
                  width: box.width,
                  height: box.height,
                }}
              />
            ) : null,
          )}
        </div>
      </div>
    </div>
  )
}

export function SourceViewer({ document: doc, proposal, onSourceViewed }) {
  const showPage = (doc?.page_count || 0) > 0
  const tabs = [
    {
      id: 'text',
      label: t('review.source.tabText'),
      content: <TextSource doc={doc} proposal={proposal} onViewed={onSourceViewed} />,
    },
    ...(showPage
      ? [
          {
            id: 'page',
            label: t('review.source.tabPage'),
            content: <PageSource doc={doc} proposal={proposal} onViewed={onSourceViewed} />,
          },
        ]
      : []),
  ]

  return (
    <motionSection className="ws-source-viewer">
      <Tabs key={proposal?.id} tabs={tabs} defaultId="text" />
    </motionSection>
  )
}

function motionSection({ className, children }) {
  return <section className={className}>{children}</section>
}
