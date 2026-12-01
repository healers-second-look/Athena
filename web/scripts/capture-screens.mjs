#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const OUT = join(ROOT, '.screens')
const CHROME =
  process.env.CHROME_PATH ||
  '/Users/trickyoutlaw/Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
const BASE_SIGNIN = process.env.PREVIEW_URL || 'http://127.0.0.1:4179'
const BASE_UI = process.env.DEV_URL || 'http://127.0.0.1:4180'

mkdirSync(OUT, { recursive: true })

const shots = [
  { slug: 'sign-in', path: '/w/sign-in', base: BASE_SIGNIN },
  { slug: 'ui', path: '/w/ui?preview=1', base: BASE_UI },
]

const themes = ['light', 'dark', 'high-contrast']
const sizes = ['1400x900', '390x844']

const chromeArgs = (w, h, file, url) => [
  '--headless',
  '--disable-gpu',
  '--no-sandbox',
  '--disable-dev-shm-usage',
  '--hide-scrollbars',
  `--window-size=${w},${h}`,
  `--screenshot=${file}`,
  '--timeout=12000',
  '--run-all-compositor-stages-before-draw',
  url,
]

for (const entry of shots) {
  for (const theme of themes) {
    for (const size of sizes) {
      const [w, hi] = size.split('x')
      const name = `${entry.slug}_${theme}_${size}.png`
      const file = join(OUT, name)
      const sep = entry.path.includes('?') ? '&' : '?'
      const url = `${entry.base}${entry.path}${sep}_theme=${theme}`
      const result = spawnSync(CHROME, chromeArgs(w, hi, file, url), {
        encoding: 'utf8',
        timeout: 25000,
      })
      if (result.status !== 0 && result.error) {
        console.error('FAIL', name, result.error.message)
        process.exitCode = 1
      } else {
        console.log('OK', name)
      }
    }
  }
}