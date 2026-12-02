import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import en from './locales/en.json'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

function walkJsx(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...walkJsx(full))
    else if (name.endsWith('.jsx') && !name.endsWith('.test.jsx')) out.push(full)
  }
  return out
}

const FORBIDDEN_RE = [
  /\brecommended treatment\b/i,
  /\brecommend\b/i,
  /\bproven\b/i,
  /\bwill work\b/i,
  /\bprescribe\b/i,
  /\bdiagnosis:\b/i,
  /\bguaranteed\b/i,
  /\bcure\b/i,
]

const REQUIRED_PHYSICIAN_RE = /for physician review/i

function walkStrings(value, out = []) {
  if (typeof value === 'string') out.push(value)
  else if (value && typeof value === 'object') {
    for (const v of Object.values(value)) walkStrings(v, out)
  }
  return out
}

describe('workspace i18n', () => {
  it('en.json passes copy rules', () => {
    const strings = walkStrings(en)
    const blob = strings.join('\n')
    for (const re of FORBIDDEN_RE) {
      expect(re.test(blob), `forbidden phrase matched ${re}`).toBe(false)
    }
    expect(en['tier2.signalNote'].toLowerCase()).toContain('not clinical evidence')
    for (const key of ['ask.caption', 'trials.intro', 'trials.access.hint', 'auth.signIn.subtitle']) {
      expect(REQUIRED_PHYSICIAN_RE.test(en[key]), `missing physician-review wording in ${key}`).toBe(true)
    }
  })

  it('has no raw JSX text literals in workspace screens', () => {
    const files = walkJsx(ROOT)
    const offenders = []
    const re = />([^<]+)</g
    for (const file of files) {
      let src = readFileSync(file, 'utf8')
      while (/\{[^{}]*\}/.test(src)) src = src.replace(/\{[^{}]*\}/g, '')
      let m
      while ((m = re.exec(src))) {
        const text = m[1].trim()
        if (!/[A-Za-z]{2,}/.test(text)) continue
        if (text === '+' || text === '?') continue
        offenders.push(`${file}: "${text}"`)
      }
    }
    expect(offenders).toEqual([])
  })
})