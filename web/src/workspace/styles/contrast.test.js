import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// Reads the real tokens.css and checks every text/background pair the
// workspace draws, per theme, at WCAG AA (4.5:1).
const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), 'tokens.css'), 'utf8')

function block(selectorStart) {
  const i = css.indexOf(selectorStart)
  if (i < 0) throw new Error(`no block ${selectorStart}`)
  const open = css.indexOf('{', i)
  const close = css.indexOf('}', open)
  const vars = {}
  for (const m of css.slice(open + 1, close).matchAll(/--([\w-]+):\s*([^;]+);/g)) {
    vars[m[1]] = m[2].trim()
  }
  return vars
}

const base = block(':root,')
const THEMES = {
  light: base,
  dark: { ...base, ...block("[data-theme='dark']") },
  'high-contrast': { ...base, ...block("[data-theme='high-contrast']") },
}

function resolve(vars, name, depth = 0) {
  const v = vars[name]
  if (!v) throw new Error(`missing --${name}`)
  const ref = v.match(/^var\(--([\w-]+)\)$/)
  if (ref && depth < 5) return resolve(vars, ref[1], depth + 1)
  return v
}

function parseHex(hex) {
  const h = hex.replace('#', '')
  const n = parseInt(h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

function luminance(rgb) {
  const s = rgb.map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * s[0] + 0.7152 * s[1] + 0.0722 * s[2]
}

function contrast(a, b) {
  const [l1, l2] = [luminance(parseHex(a)), luminance(parseHex(b))]
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}

const PAIRS = [
  ['ink', 'parchment'],
  ['ink', 'surface'],
  ['ink', 'surface-alt'],
  ['ink-soft', 'surface'],
  ['accent-fg', 'parchment'],
  ['accent-fg', 'surface'],
  ['alert-info', 'alert-info-bg'],
  ['alert-advisory', 'alert-advisory-bg'],
  ['alert-caution', 'alert-caution-bg'],
  ['alert-warning', 'alert-warning-bg'],
]

describe('token text contrast (WCAG AA)', () => {
  for (const [theme, vars] of Object.entries(THEMES)) {
    for (const [fg, bg] of PAIRS) {
      it(`${theme}: --${fg} on --${bg} >= 4.5:1`, () => {
        const ratio = contrast(resolve(vars, fg), resolve(vars, bg))
        expect(ratio).toBeGreaterThanOrEqual(4.5)
      })
    }
  }
})
