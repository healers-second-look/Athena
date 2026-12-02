import { describe, expect, it } from 'vitest'
import {
  cardShowsVerified,
  effectiveLowConfidenceFields,
  groupProposals,
  isLowRisk,
  scaleEvidenceBox,
} from './reviewUtils.js'

describe('reviewUtils', () => {
  it('scaleEvidenceBox maps 200dpi box onto display width', () => {
    const box = { x: 100, y: 50, w: 200, h: 80 }
    const out = scaleEvidenceBox(box, 0.75, 600, 1200)
    expect(out.left).toBe(37.5)
    expect(out.width).toBe(75)
  })

  it('flags risky proposals with conflict', () => {
    expect(isLowRisk({ conflict: { with: [] }, field_confidences: { x: 1 }, evidence_spans: { x: { verified: true } }, low_confidence_fields: [] })).toBe(false)
  })

  it('structured extractor does not flag missing confidence as low', () => {
    const p = {
      extractor: 'structured',
      field_confidences: { gene: 1, variant: 1 },
      evidence_spans: { gene: { ref: 'row:3', verified: true }, variant: { ref: 'row:3', verified: true } },
    }
    expect(effectiveLowConfidenceFields(p)).toEqual([])
    expect(cardShowsVerified(p)).toBe(true)
  })

  it('keeps "found in source" separate from low-confidence fields', () => {
    const row = {
      extractor: 'structured',
      evidence_spans: { analyte: { ref: 'row:2', verified: true } },
      field_confidences: { analyte: 1.0, value: 1.0, flag: 0.6 },
    }
    expect(cardShowsVerified(row)).toBe(true)
    expect(effectiveLowConfidenceFields(row)).toEqual(['flag'])
    expect(isLowRisk(row)).toBe(false)
  })

  it('is not found in source when any span is unverified or there are none', () => {
    expect(cardShowsVerified({ evidence_spans: {} })).toBe(false)
    expect(
      cardShowsVerified({
        evidence_spans: { a: { start: 0, end: 3, verified: true }, b: { start: 0, end: 3, verified: false } },
      }),
    ).toBe(false)
  })
})
describe('groupProposals keys', () => {
  it('keeps one group per document even before the document list loads', () => {
    const groups = groupProposals(
      [
        { id: 'p1', document_id: 'd1', event_type: 'BIOMARKER', status: 'pending' },
        { id: 'p2', document_id: 'd2', event_type: 'LAB', status: 'pending' },
      ],
      {},
    )
    expect(groups.map((g) => g.documentId)).toEqual(['d1', 'd2'])
  })
})
