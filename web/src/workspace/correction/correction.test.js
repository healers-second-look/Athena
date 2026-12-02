import { describe, expect, it, beforeEach, vi } from 'vitest'
import { clearTypedDraft, readTypedDraft, writeTypedDraft } from './correctionStorage.js'
import {
  defaultSelection,
  filterPlanBySelection,
  proposalIdsForInterpret,
  selectionCount,
} from './planUtils.js'
import { recorderReducer, initialRecorderState } from '../voice/recorderReducer.js'

const plan = {
  plan_token: 'tok',
  proposal_ids: ['a', 'b'],
  edits: [{ proposal_id: 'a', field: 'value', before: '3+', after: '2+' }],
  accept: [{ proposal_id: 'b' }],
  reject: [],
  new: [],
  unclear: null,
  drops: [],
}

describe('correctionStorage', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  it('round-trips typed draft per case', () => {
    writeTypedDraft('case-1', 'hello')
    expect(readTypedDraft('case-1')).toBe('hello')
    expect(readTypedDraft('case-2')).toBe('')
    clearTypedDraft()
    expect(readTypedDraft('case-1')).toBe('')
  })

  it('never uses localStorage', () => {
    writeTypedDraft('c', 'x')
    const ls = globalThis.localStorage
    if (ls) expect(ls.getItem('ws-correction-draft')).toBeNull()
  })
})

describe('planUtils', () => {
  it('limits proposal ids', () => {
    const many = Array.from({ length: 60 }, (_, i) => ({
      id: `p${i}`,
      document_id: i < 30 ? 'd1' : 'd2',
    }))
    const ids = proposalIdsForInterpret(many, 'p5')
    expect(ids.length).toBeLessThanOrEqual(50)
    expect(ids.every((id) => id.startsWith('p'))).toBe(true)
  })

  it('filters plan by checkbox selection', () => {
    const sel = defaultSelection(plan)
    sel.delete('accept:b')
    const filtered = filterPlanBySelection(plan, sel)
    expect(filtered.edits).toHaveLength(1)
    expect(filtered.accept).toHaveLength(0)
    expect(selectionCount(sel, plan)).toBe(1)
  })
})

describe('keyboard guard', () => {
  it('recorder ignores tick when idle', () => {
    const s = recorderReducer(initialRecorderState, { type: 'TICK', elapsedS: 10 })
    expect(s.phase).toBe('idle')
  })
})

vi.mock('../data/useResource.js', () => ({
  interpretReview: vi.fn(),
  applyReviewPlan: vi.fn(),
  transcribeReviewAudio: vi.fn(),
}))
describe('proposalIdsForInterpret scope', () => {
  it('falls back to every pending fact when the filtered view is empty', () => {
    const all = [
      { id: 'a', status: 'pending' },
      { id: 'b', status: 'accepted' },
      { id: 'c', status: 'pending' },
    ]
    expect(proposalIdsForInterpret([], null, all)).toEqual(['a', 'c'])
    expect(proposalIdsForInterpret([all[0]], null, all)).toEqual(['a'])
  })
})
