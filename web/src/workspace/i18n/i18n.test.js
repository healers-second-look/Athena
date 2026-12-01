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

const FORBIDDEN = [
  'recommended treatment',
  'proven',
  'will work',
  'prescribe',
  'diagnosis:',
  'guaranteed',
]

describe('workspace i18n', () => {
  it('en.json passes copy rules', () => {
    const blob = JSON.stringify(en).toLowerCase()
    for (const phrase of FORBIDDEN) {
      expect(blob.includes(phrase), `forbidden phrase: ${phrase}`).toBe(false)
    }
    expect(en['tier2.signalNote'].toLowerCase()).toContain('not clinical evidence')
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