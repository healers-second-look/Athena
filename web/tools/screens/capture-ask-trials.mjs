#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const TOOL_ROOT = dirname(fileURLToPath(import.meta.url))
const WEB_ROOT = join(TOOL_ROOT, '../..')
const OUT = join(WEB_ROOT, '.screens')
const BASE = process.env.WS_BASE || 'http://127.0.0.1:5173'
const API = process.env.WS_API || 'http://127.0.0.1:8001'
const caseId = process.env.CAPTURE_CASE || 'a9441538-e319-4f43-b735-279e135da96c'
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
    body: JSON.stringify({ email: env.ATHENA_DEV_LOGIN_EMAIL, password: env.ATHENA_DEV_LOGIN_PASSWORD }),
  })
  if (!res.ok) throw new Error(`login failed ${res.status}`)
  const data = await res.json()
  const raw = res.headers.getSetCookie?.() || []
  const cookie = raw.map((c) => c.split(';')[0]).join('; ')
  return { cookie, csrf: data.csrf_token || '' }
}

async function main() {
  await mkdir(OUT, { recursive: true })
  const auth = await login()
  const runner = join(TOOL_ROOT, 'capture-ask-runner.mjs')
  await writeFile(
    runner,
    `
import { chromium } from 'playwright'
const auth = ${JSON.stringify(auth)}
const BASE = ${JSON.stringify(BASE)}
const OUT = ${JSON.stringify(OUT)}
const caseId = ${JSON.stringify(caseId)}

async function theme(page, light) {
  if (!light) {
    await page.addInitScript(() => localStorage.setItem('ws-theme', 'dark'))
    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  }
}

async function shot(page, name, w, h, light = true) {
  await page.setViewportSize({ width: w, height: h })
  await theme(page, light)
  await page.waitForTimeout(300)
  await page.screenshot({ path: OUT + '/' + name + '.png', fullPage: true })
}

const browser = await chromium.launch()
const ctx = await browser.newContext()
await ctx.addCookies(auth.cookie.split('; ').filter(Boolean).map((p) => {
  const i = p.indexOf('=')
  return { name: p.slice(0, i), value: p.slice(i + 1), url: BASE }
}))
const page = await ctx.newPage()
await page.setViewportSize({ width: 1440, height: 900 })
await page.goto(BASE + '/w/cases/' + caseId + '/ask', { waitUntil: 'domcontentloaded', timeout: 90000 })
const input = page.locator('#ws-ask-input')
await input.fill('What documented options exist after progression on palbociclib for PIK3CA E542K?')
await page.locator('.ws-ask-composer').getByRole('button', { name: /^Send$/i }).click()
await page.waitForSelector('[data-testid="ask-pending"]', { timeout: 15000 })
await shot(page, 'ask-waiting-light-1440', 1440, 900, true)
await page.waitForSelector('.ws-ask-cite', { timeout: 180000 })
await page.goto(BASE + '/w/cases/' + caseId + '/overview', { waitUntil: 'domcontentloaded' })
await page.getByRole('button', { name: /Ask Athena/i }).click({ timeout: 10000 })
await page.waitForSelector('.ws-ask-cite', { timeout: 60000 })
await page.getByRole('button', { name: /Source 1/i }).click()
await page.waitForTimeout(400)
await shot(page, 'ask-rail-answer-source-light-1440', 1440, 900, true)
await shot(page, 'ask-rail-answer-source-dark-1440', 1440, 900, false)
await page.keyboard.press('Escape')

await page.goto(BASE + '/w/cases/' + caseId + '/trials', { waitUntil: 'domcontentloaded' })
await page.waitForTimeout(2000)
await shot(page, 'trials-tab-light-1440', 1440, 900, true)
await page.getByPlaceholder(/Drug name/i).fill('alpelisib')
await page.locator('.ws-access-pathways').getByRole('button', { name: 'Search', exact: true }).click()
await page.waitForTimeout(1500)
await shot(page, 'access-alpelisib-light-1440', 1440, 900, true)

await page.getByPlaceholder(/Drug name/i).fill('trastuzumab deruxtecan')
await page.locator('.ws-access-pathways').getByRole('button', { name: 'Search', exact: true }).click()
await page.waitForTimeout(1500)
await shot(page, 'access-tdxd-light-1440', 1440, 900, true)

await page.goto(BASE + '/w/cases/' + caseId + '/ask', { waitUntil: 'domcontentloaded' })
await shot(page, 'ask-tab-phone-light-390', 390, 844, true)
await shot(page, 'ask-tab-phone-dark-390', 390, 844, false)

await browser.close()
`,
  )
  const install = spawnSync('npm', ['install'], { cwd: TOOL_ROOT, stdio: 'inherit' })
  if (install.status !== 0) process.exit(install.status || 1)
  const run = spawnSync('node', [runner], { cwd: TOOL_ROOT, stdio: 'inherit', timeout: 600000 })
  process.exit(run.status || 0)
}

main().catch((e) => {
  console.error(e.message)
  process.exit(1)
})