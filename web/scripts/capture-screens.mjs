#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { access, mkdir, readFile, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const OUT = join(ROOT, '.screens')
const BASE = process.env.WS_BASE || 'http://127.0.0.1:5173'
const API = process.env.WS_API || 'http://localhost:8001'
const ENV_FILE = process.env.ATHENA_ENV_FILE || join(
  process.env.HOME,
  '.swarm/worktrees/Athena/ui-integration/.env.dev.local',
)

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
  const listed = await fetch(`${API}/api/cases?limit=1`, {
    headers: { Accept: 'application/json', Cookie: auth.cookie },
  })
  const caseId = (await listed.json()).items?.[0]?.id
  if (!caseId) throw new Error('no seeded cases')

  const runner = join(OUT, 'capture-runner.mjs')
  await writeFile(
    runner,
    `
import { chromium } from 'playwright'
const auth = ${JSON.stringify(auth)}
const BASE = ${JSON.stringify(BASE)}
const OUT = ${JSON.stringify(OUT)}
const caseId = ${JSON.stringify(caseId)}
const shots = [
  { name: 'patients-light-1400', url: BASE + '/w', w: 1400, h: 900, theme: 'light', clickNew: false },
  { name: 'patients-dark-1400', url: BASE + '/w', w: 1400, h: 900, theme: 'dark' },
  { name: 'patients-light-390', url: BASE + '/w', w: 390, h: 844, theme: 'light' },
  { name: 'new-patient-1400', url: BASE + '/w', w: 1400, h: 900, theme: 'light', clickNew: true },
  { name: 'case-overview-1400', url: BASE + '/w/cases/' + caseId + '/overview', w: 1400, h: 900, theme: 'light' },
  { name: 'timeline-1400', url: BASE + '/w/cases/' + caseId + '/timeline', w: 1400, h: 900, theme: 'light' },
]
const browser = await chromium.launch()
const ctx = await browser.newContext()
await ctx.addCookies(auth.cookie.split('; ').filter(Boolean).map((p) => {
  const i = p.indexOf('=')
  return { name: p.slice(0, i), value: p.slice(i + 1), url: BASE }
}))
const page = await ctx.newPage()
for (const s of shots) {
  await page.setViewportSize({ width: s.w, height: s.h })
  if (s.theme === 'dark') await page.addInitScript(() => localStorage.setItem('ws-theme', 'dark'))
  await page.goto(s.url, { waitUntil: 'networkidle' })
  if (s.theme === 'dark') await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  if (s.clickNew) {
    const btn = page.getByRole('button', { name: /New patient/i })
    if (await btn.count()) await btn.click()
    await page.waitForTimeout(400)
  }
  await page.screenshot({ path: OUT + '/' + s.name + '.png', fullPage: true })
}
await page.goto(BASE + '/w/cases/' + caseId + '/overview', { waitUntil: 'networkidle' })
const chip = page.locator('.ws-source-chip').first()
if (await chip.count()) {
  await chip.click()
  await page.waitForTimeout(300)
  await page.screenshot({ path: OUT + '/provenance-drawer-1400.png', fullPage: true })
}
await browser.close()
`,
  )

  const pwCache = join(homedir(), 'Library/Caches/ms-playwright')
  const headlessShell = join(pwCache, 'chromium_headless_shell-1148/chrome-mac/headless_shell')
  let haveBrowser = false
  try {
    await access(headlessShell)
    haveBrowser = true
  } catch {
    /* install below */
  }
  if (!haveBrowser) {
    const install = spawnSync('node', ['node_modules/playwright/cli.js', 'install', 'chromium'], {
      cwd: ROOT,
      stdio: 'inherit',
      timeout: 600000,
      env: { ...process.env, PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT: '300000' },
    })
    if (install.status !== 0) process.exit(install.status || 1)
  }
  const run = spawnSync('node', [runner], { cwd: ROOT, stdio: 'inherit', timeout: 180000 })
  process.exit(run.status || 0)
}

main().catch((e) => {
  console.error(e.message)
  process.exit(1)
})