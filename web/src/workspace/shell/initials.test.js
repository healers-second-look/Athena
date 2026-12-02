import { describe, expect, it } from 'vitest'
import { initials } from './TopBar.jsx'

describe('initials', () => {
  it('skips titles and parenthetical notes', () => {
    expect(initials('Dr Test (synthetic)')).toBe('TE')
    expect(initials('Dr Asha Rao')).toBe('AR')
    expect(initials('Prof. K. Menon')).toBe('KM')
  })
  it('handles empty and single names', () => {
    expect(initials('')).toBe('?')
    expect(initials('Meera')).toBe('ME')
  })
})
