import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const chatCss = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), 'chat.css'),
  'utf8',
)
const tokensCss = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), '../workspace/styles/tokens.css'),
  'utf8',
)

function readVar(css, name) {
  const m = css.match(new RegExp(`--${name}:\\s*([^;]+);`))
  return m?.[1]?.trim().toLowerCase()
}

describe('shared chat tokens', () => {
  it('chat.css imports workspace tokens', () => {
    expect(chatCss).toContain("@import '../workspace/styles/tokens.css'")
  })

  it('keeps sage and parchment values in tokens', () => {
    expect(readVar(tokensCss, 'sage')).toBe('#7fa98f')
    expect(readVar(tokensCss, 'parchment')).toBe('#f7f5f0')
    expect(readVar(tokensCss, 'sage-dark')).toBe('#3f6750')
  })
})