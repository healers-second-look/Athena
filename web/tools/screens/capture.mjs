#!/usr/bin/env node
/**
 * Workspace UI screenshots. Install: npm --prefix web/tools/screens install
 * Run: node web/tools/screens/capture.mjs
 */
import { spawnSync } from 'node:child_process'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const TOOL_ROOT = dirname(fileURLToPath(import.meta.url))
const WEB_ROOT = join(TOOL_ROOT, '../..')
const OUT = join(WEB_ROOT, '.screens')
const BASE = process.env.WS_BASE || 'http://127.0.0.1:5173'
const API = process.env.WS_API || 'http://localhost:8001'
const ENV_FILE =
  process.env.ATHENA_ENV_FILE ||
  join(homedir(), '.swarm/worktrees/Athena/ui-integration/.env.dev.local')

function parseEnv(text) {
  const out = {}
  for (const line of text.split('\n')) {
    const m = line.match(/^([A-Z0-9_]+)=(.*)$/)
    if (m) out[m[1]] = m[2].replace(/^"|"$/g, '')
  }
  return out
}

async function login() {
  const env = parseEnv(await readFile(ENV_FILE, 'utf8'))
  const res = await fetch(`${API}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({
      email: env.ATHENA_DEV_LOGIN_EMAIL,
      password: env.ATHENA_DEV_LOGIN_PASSWORD,
    }),
  })
  if (!res.ok) throw new Error(`login failed ${res.status}`)
  const data = await res.json()
  const raw = res.headers.getSetCookie?.() || []
  const cookie = raw.map((c) => c.split(';')[0]).join('; ')
  if (!cookie) throw new Error('no session cookie from login')
  return { cookie, csrf: data.csrf_token || '' }
}

async function main() {
  await mkdir(OUT, { recursive: true })
  const auth = await login()
  const listed = await fetch(`${API}/api/cases?limit=5&filter=needs_review`, {
    headers: { Accept: 'application/json', Cookie: auth.cookie },
  })
  const body = await listed.json()
  const items = body.items || []
  const pick =
    process.env.CAPTURE_CASE ||
    items.find((c) => (c.counts?.conflicts || 0) > 0)?.id ||
    items[0]?.id
  if (!pick) throw new Error('no case with review content')

  const runner = join(TOOL_ROOT, 'capture-runner.mjs')
  await writeFile(
    runner,
    `
import { chromium } from 'playwright'
const auth = ${JSON.stringify(auth)}
const BASE = ${JSON.stringify(BASE)}
const OUT = ${JSON.stringify(OUT)}
const caseId = ${JSON.stringify(pick)}

async function theme(page, light) {
  if (!light) {
    await page.addInitScript(() => localStorage.setItem('ws-theme', 'dark'))
    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  }
}

async function shot(page, name, w, h, light = true) {
  await page.setViewportSize({ width: w, height: h })
  if (!light) await page.addInitScript(() => localStorage.setItem('ws-theme', 'dark'))
  await page.waitForTimeout(300)
  if (!light) await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  await page.screenshot({ path: OUT + '/' + name + '.png', fullPage: true })
}

const browser = await chromium.launch()
const ctx = await browser.newContext()
await ctx.addCookies(auth.cookie.split('; ').filter(Boolean).map((p) => {
  const i = p.indexOf('=')
  return { name: p.slice(0, i), value: p.slice(i + 1), url: BASE }
}))
const page = await ctx.newPage()

await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded', timeout: 90000 })
await page.waitForTimeout(2000)
await shot(page, 'review-split-text-light-1440', 1440, 900, true)

for (const [cor, name] of [
  ['idle', 'correction-bar-idle'],
  ['recording', 'correction-bar-recording'],
  ['transcript', 'correction-transcript'],
  ['readback', 'correction-readback'],
]) {
  await page.goto(BASE + '/w/ui?preview=1&correction=' + cor, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(400)
  await shot(page, name + '-light-1440', 1440, 900, true)
  await shot(page, name + '-light-390', 390, 844, true)
  await shot(page, name + '-dark-1440', 1440, 900, false)
}
await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded' })

const cards = page.locator('.ws-proposal-card')
const n = await cards.count()
for (let i = 0; i < n; i++) {
  const card = cards.nth(i)
  const text = await card.innerText()
  if (text.includes('Not found in source')) {
    await card.click()
    break
  }
  if (text.match(/page/i)) {
    await card.click()
    break
  }
}
await page.waitForTimeout(1200)
await page.locator('button', { hasText: 'Page' }).first().click({ timeout: 5000 }).catch(() => {})
await shot(page, 'review-split-page-light-1440', 1440, 900, true)

await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded' })
const conflictChip = page.getByRole('button', { name: /Conflicts/i })
if (await conflictChip.count()) await conflictChip.click()
await page.waitForTimeout(500)
const compareBtn = page.getByRole('button', { name: /Compare/i }).first()
if (await compareBtn.count()) {
  await compareBtn.click()
  await page.waitForTimeout(800)
  await shot(page, 'review-compare-light-1440', 1440, 900, true)
  await page.keyboard.press('Escape')
}

const editButtons = page.getByRole('button', { name: /^Edit$/i })
if (await editButtons.count()) {
  await editButtons.first().click()
  await page.waitForTimeout(600)
  await shot(page, 'review-edit-light-1440', 1440, 900, true)
  await page.getByRole('button', { name: /close/i }).first().click({ timeout: 3000 }).catch(() => {})
}

await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded' })
await page.getByRole('button', { name: /Upload reports/i }).click()
await page.waitForTimeout(500)
await shot(page, 'review-upload-panel-light-1440', 1440, 900, true)

await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded' })
await page.getByRole('button', { name: /^Ready/i }).click({ timeout: 5000 }).catch(() => {})
await page.waitForTimeout(600)
const stickyConfirm = page.locator('.ws-sticky-action button').first()
if (await stickyConfirm.count()) {
  await stickyConfirm.click()
  await page.waitForTimeout(500)
  await shot(page, 'review-bulk-confirm-light-1440', 1440, 900, true)
}

await page.goto(BASE + '/w/cases/' + caseId + '/review', { waitUntil: 'domcontentloaded' })
await shot(page, 'review-phone-light-390', 390, 844, true)
await shot(page, 'review-dark-1440', 1440, 900, false)

await page.goto(BASE + '/w/cases/' + caseId + '/overview', { waitUntil: 'domcontentloaded' })
await page.getByRole('button', { name: /Ask Athena/i }).click({ timeout: 8000 })
await page.waitForTimeout(600)
const q = page.locator('#ws-ask-input')
await q.fill('What documented options exist after progression on palbociclib for PIK3CA E542K?')
await page.getByRole('button', { name: /^Send$/i }).click()
await page.waitForSelector('.ws-ask-cite', { timeout: 120000 })
await page.getByRole('button', { name: /Source 1/i }).click()
await page.waitForTimeout(500)
await shot(page, 'ask-rail-answer-source-light-1440', 1440, 900, true)
await shot(page, 'ask-rail-answer-source-dark-1440', 1440, 900, false)
await page.keyboard.press('Escape')
await q.fill('Please drop one claim for the UI test')
await page.getByRole('button', { name: /^Send$/i }).click()
await page.waitForSelector('.ws-ask-removed', { timeout: 60000 }).catch(() => {})
await page.waitForTimeout(400)
await shot(page, 'ask-removed-footer-light-1440', 1440, 900, true)
await q.fill('What about ZZFAKE1 Z999Z?')
await page.getByRole('button', { name: /^Send$/i }).click()
await page.waitForSelector('.ws-ask-answer', { timeout: 60000 })
await shot(page, 'ask-refusal-light-1440', 1440, 900, true)
q.fill('trigger budget_exhausted')
await page.getByRole('button', { name: /^Send$/i }).click()
await page.waitForTimeout(800)
await shot(page, 'ask-waiting-light-1440', 1440, 900, true).catch(() => {})

await page.goto(BASE + '/w/cases/' + caseId + '/trials', { waitUntil: 'domcontentloaded' })
await page.waitForTimeout(1500)
await shot(page, 'trials-tab-light-1440', 1440, 900, true)
await page.getByPlaceholder(/Drug name/i).fill('alpelisib')
await page.getByRole('button', { name: /Search/i }).click()
await page.waitForTimeout(1200)
await shot(page, 'access-alpelisib-light-1440', 1440, 900, true)
await page.getByPlaceholder(/Drug name/i).fill('trastuzumab deruxtecan')
await page.getByRole('button', { name: /Search/i }).click()
await page.waitForTimeout(1200)
await shot(page, 'access-tdxd-light-1440', 1440, 900, true)

await page.goto(BASE + '/w/cases/' + caseId + '/ask', { waitUntil: 'domcontentloaded' })
await shot(page, 'ask-tab-phone-light-390', 390, 844, true)
await shot(page, 'ask-tab-phone-dark-390', 390, 844, false)

await browser.close()
`,
  )

  const install = spawnSync('npm', ['install'], { cwd: TOOL_ROOT, stdio: 'inherit' })
  if (install.status !== 0) process.exit(install.status || 1)
  const run = spawnSync('node', [runner], { cwd: TOOL_ROOT, stdio: 'inherit', timeout: 300000 })
  process.exit(run.status || 0)
}

main().catch((e) => {
  console.error(e.message)
  process.exit(1)
})