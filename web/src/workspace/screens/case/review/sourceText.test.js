import { describe, expect, it } from 'vitest'
import { renderDeidText } from './SourceViewer.jsx'

const marks = (parts) => parts.filter((p) => p.type === 'mark').map((p) => p.value)
const joined = (parts) => parts.map((p) => p.value).join('')

describe('renderDeidText', () => {
  const text = 'Diagnosis: carcinoma. Comorbidities: Type 2 diabetes. ECOG 1.'
  const s = text.indexOf('Comorbidities')
  const e = text.indexOf('ECOG') - 1

  it('renders the text exactly once when several fields share one quote', () => {
    const parts = renderDeidText(text, [
      { start: s, end: e, verified: true },
      { start: s, end: e, verified: true },
    ])
    expect(joined(parts)).toBe(text)
    expect(marks(parts)).toEqual([text.slice(s, e)])
  })

  it('merges overlapping spans', () => {
    const parts = renderDeidText(text, [
      { start: s, end: s + 20, verified: true },
      { start: s + 10, end: e, verified: true },
    ])
    expect(joined(parts)).toBe(text)
    expect(marks(parts)).toEqual([text.slice(s, e)])
  })

  it('does not highlight unverified spans', () => {
    const parts = renderDeidText(text, [{ start: 0, end: 9, verified: false }])
    expect(marks(parts)).toEqual([])
    expect(joined(parts)).toBe(text)
  })
})
