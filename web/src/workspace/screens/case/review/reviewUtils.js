import { t } from '../../../i18n/index.js'

const DECIDED = new Set(['accepted', 'rejected', 'duplicate'])
const LOW_CONF = 0.7

export function isReviewed(status) {
  return DECIDED.has(status)
}

export function isPending(status) {
  return status === 'pending' || status === 'edited'
}

export function spanVerified(proposal, field) {
  const span = proposal.evidence_spans?.[field]
  return span?.verified === true
}

export function isStructuredSource(proposal) {
  return proposal?.extractor === 'structured'
}

/** Client-side low-confidence fields (do not trust server list alone). */
export function isFieldLowConfidence(proposal, field) {
  const span = proposal.evidence_spans?.[field]
  const verified = spanVerified(proposal, field)
  const conf = proposal.field_confidences?.[field]
  if (isStructuredSource(proposal)) {
    if (conf != null && conf < LOW_CONF) return true
    if (span != null && !verified) return true
    return false
  }
  if (conf != null && conf < LOW_CONF) return true
  if (!verified) return true
  return false
}

export function effectiveLowConfidenceFields(proposal) {
  const fields = new Set([
    ...Object.keys(proposal.field_confidences || {}),
    ...Object.keys(proposal.evidence_spans || {}),
  ])
  return [...fields].filter((f) => isFieldLowConfidence(proposal, f)).sort()
}

/**
 * "Found in source": every evidence span the extractor produced was checked
 * against the document (quote or structured row). This is independent of
 * low-confidence fields, which the card lists separately — a lab row that was
 * found but whose flag the parser was unsure of is still found in source.
 */
export function cardShowsVerified(proposal) {
  const keys = Object.keys(proposal.evidence_spans || {})
  if (!keys.length) return false
  return keys.every((f) => spanVerified(proposal, f))
}

export function fieldVerified(proposal) {
  return cardShowsVerified(proposal)
}

export function isLowRisk(proposal) {
  if (proposal.conflict) return false
  if (effectiveLowConfidenceFields(proposal).length > 0) return false
  return cardShowsVerified(proposal)
}

const BULK_MIN_CONFIDENCE = 0.95
// Computed by the parser from other fields, not read from the source.
const BULK_DERIVED_FIELDS = new Set(['flag'])

/** Same rule as the server's `bulk_accept_eligible`: offer only what it will accept. */
export function isBulkReady(proposal) {
  if (!isPending(proposal.status)) return false
  if (proposal.extractor !== 'structured') return false
  if (proposal.conflict) return false
  const spans = proposal.evidence_spans || {}
  if (!Object.values(spans).some((s) => s && s.verified === true)) return false
  for (const [field, conf] of Object.entries(proposal.field_confidences || {})) {
    if (BULK_DERIVED_FIELDS.has(field)) continue
    if (conf < BULK_MIN_CONFIDENCE) return false
    const span = spans[field]
    if (span && span.verified !== true) return false
  }
  return proposal.occurred_on != null
}

export function proposalHeadline(proposal) {
  const p = proposal.payload || {}
  const type = proposal.event_type
  if (type === 'BIOMARKER_MEASURED') {
    return t('review.headline.biomarker', { name: p.name, value: p.value })
  }
  if (type === 'ALTERATION_OBSERVED') {
    const vaf = p.vaf != null ? t('review.headline.vaf', { pct: Math.round(p.vaf * 100) }) : ''
    return t('review.headline.alteration', { gene: p.gene, variant: p.variant, vaf })
  }
  if (type === 'PERFORMANCE_STATUS') {
    const day = proposal.occurred_on || p.assessed_on || ''
    const date = day ? ` · ${day}` : ''
    return t('review.headline.performance', { scale: p.scale, value: p.value, date })
  }
  if (type === 'LAB_RESULT') {
    const flag = p.flag && p.flag !== 'normal' ? ` (${p.flag})` : ''
    return t('review.headline.lab', {
      analyte: p.analyte,
      value: p.value,
      unit: p.unit || '',
      flag,
    })
  }
  if (type === 'TREATMENT_LINE') {
    return t('review.headline.treatment', { regimen: p.regimen, action: p.action })
  }
  if (type === 'DISEASE_ASSESSMENT') {
    return t('review.headline.disease', { status: p.status })
  }
  if (type === 'COMORBIDITY') {
    return t('review.headline.comorbidity', { condition: p.condition })
  }
  if (type === 'CLINICAL_QUESTION') {
    return p.text
  }
  return type.replace(/_/g, ' ')
}

export function provenanceLabel(proposal) {
  const ex = proposal.extractor
  if (ex === 'doctor_entered') return t('review.sourceLine.doctor')
  if (ex === 'structured') return t('review.sourceLine.structured')
  const span = Object.values(proposal.evidence_spans || {})[0]
  if (span?.page != null) return t('review.sourceLine.page', { page: span.page })
  if (span?.ref) return t('review.sourceLine.row', { ref: span.ref })
  if (ex === 'vision') return t('review.sourceLine.vision')
  return t('review.sourceLine.report')
}

export function filterQueue(proposals, filterId) {
  switch (filterId) {
    case 'needs':
      return proposals.filter(
        (p) =>
          isPending(p.status) &&
          (effectiveLowConfidenceFields(p).length > 0 || !cardShowsVerified(p)),
      )
    case 'conflicts':
      return proposals.filter((p) => p.conflict && isPending(p.status))
    case 'ready':
      return proposals.filter((p) => isBulkReady(p))
    case 'done':
      return proposals.filter((p) => isReviewed(p.status))
    case 'all':
    default:
      return proposals.filter((p) => isPending(p.status) || p.status === 'edited')
  }
}

export function filterCounts(proposals) {
  const pending = proposals.filter((p) => isPending(p.status))
  return {
    all: pending.length,
    needs: pending.filter(
      (p) => effectiveLowConfidenceFields(p).length > 0 || !cardShowsVerified(p),
    ).length,
    conflicts: pending.filter((p) => p.conflict).length,
    ready: pending.filter((p) => isBulkReady(p)).length,
    done: proposals.filter((p) => isReviewed(p.status)).length,
  }
}

/** Map 200-dpi evidence box coords onto displayed image pixels. */
export function scaleEvidenceBox(box, coordScale, renderWidth, metaWidth) {
  if (!box || !metaWidth) return null
  const scale = (renderWidth / metaWidth) * (coordScale ?? 1)
  return {
    left: box.x * scale,
    top: box.y * scale,
    width: box.w * scale,
    height: box.h * scale,
  }
}

export function groupProposals(proposals, documentsById) {
  const byDoc = new Map()
  for (const p of proposals) {
    const doc = documentsById[p.document_id]
    const key = p.document_id
    if (!byDoc.has(key)) {
      byDoc.set(key, { documentId: key, doc, byType: new Map(), duplicates: [] })
    }
    const bucket = byDoc.get(key)
    if (p.status === 'duplicate') {
      bucket.duplicates.push(p)
      continue
    }
    const tKey = p.event_type
    if (!bucket.byType.has(tKey)) bucket.byType.set(tKey, [])
    bucket.byType.get(tKey).push(p)
  }
  return [...byDoc.values()]
}
/** Plain-language name for a source document: its classified type, else its file kind. */
export function documentLabel(doc) {
  if (!doc) return t('review.unknownDoc')
  if (doc.document_type) {
    const key = `docType.${doc.document_type}`
    const label = t(key)
    if (label !== key) return label
  }
  if (doc.kind) {
    const key = `docKind.${doc.kind}`
    const label = t(key)
    if (label !== key) return label
  }
  return t('review.unknownDoc')
}
