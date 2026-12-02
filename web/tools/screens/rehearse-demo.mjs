#!/usr/bin/env node
// Rehearse the demo script end to end in a real browser and capture slide screenshots.
//
//   node web/tools/screens/rehearse-demo.mjs            (API serving the workspace on :8000)
//
// Signs in as the demo doctor from demo/.env.demo.local, works on "Demo · Breast 01
// (synthetic)" (create it first with demo/prepare_case.py or live in the UI), times each
// step and writes PNGs to docs/research/presentation/shots/ plus timings.json.
// It changes the demo case the same way the presenter would (accept, keep, correct).
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = dirname(fileURLToPath(import.meta.url))
const REPO = join(HERE, '../../..')
const OUT = join(REPO, 'docs/research/presentation/shots')
const BASE = process.env.DEMO_BASE || 'http://localhost:8000'

const env = Object.fromEntries(
  (await readFile(join(REPO, 'demo/.env.demo.local'), 'utf8'))
    .split('\n')
    .filter((l) => l.includes('='))
    .map((l) => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim()]),
)

const timings = []
async function step(name, fn) {
  const t0 = Date.now()
  try {
    await fn()
    timings.push({ step: name, seconds: (Date.now() - t0) / 1000, ok: true })
    console.log(`ok   ${name} (${((Date.now() - t0) / 1000).toFixed(1)} s)`)
  } catch (err) {
    timings.push({ step: name, seconds: (Date.now() - t0) / 1000, ok: false, error: String(err) })
    console.log(`FAIL ${name}: ${err}`)
  }
}

await mkdir(OUT, { recursive: true })
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })
await ctx.addInitScript(() => {
  try {
    localStorage.setItem('ws-theme', JSON.stringify('light'))
  } catch {}
})
const page = await ctx.newPage()
page.on('response', async (r) => {
  if (r.status() >= 400 && r.url().includes('/api/')) {
    console.log(`  ${r.status()} ${r.request().method()} ${r.url().split('/api/')[1]} ${(await r.text()).slice(0, 300)}`)
    console.log(`  request: ${(r.request().postData() || '').slice(0, 300)}`)
  }
})
const shot = (name) => page.screenshot({ path: join(OUT, `${name}.png`) })
let caseId = null

await step('sign in', async () => {
  await page.goto(`${BASE}/w/sign-in`)
  await shot('sign-in')
  await page.locator('input[type=email]').fill(env.ATHENA_DEMO_EMAIL)
  await page.locator('input[type=password]').fill(env.ATHENA_DEMO_PASSWORD)
  await page.locator('input[type=password]').press('Enter')
  await page.getByRole('heading', { name: 'My patients' }).waitFor()
  await page.waitForTimeout(800)
  await shot('patients')
})

await step('open Breast 01', async () => {
  await page.getByText('Demo · Breast 01 (synthetic)').first().click()
  await page.waitForURL(/\/w\/cases\/[^/]+/)
  caseId = page.url().split('/w/cases/')[1].split('/')[0]
})

await step('upload panel (replayed results)', async () => {
  // Show the real stored results for the six reports without uploading again.
  const docs = await page.evaluate(async (id) => (await fetch(`/api/cases/${id}/documents`)).json(), caseId)
  const order = ['vcf', 'lab_table', 'fhir', 'imaging_report', 'discharge_summary', 'pathology']
  const queue = order.map((type) => docs.find((d) => d.document_type === type)).filter(Boolean)
  await page.route(`**/api/cases/${caseId}/documents`, async (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    await new Promise((r) => setTimeout(r, 400))
    await route.fulfill({ json: queue.shift() })
  })
  await page.goto(`${BASE}/w/cases/${caseId}/overview`)
  await page.getByRole('button', { name: 'Upload reports' }).first().click()
  await page.locator('textarea').first().fill('Kavya Raghunathan\nKMH4471902')
  const dir = join(REPO, 'demo/case_breast01')
  await page.locator('input[type=file]').setInputFiles(
    ['02_ngs_variants.vcf', '03_lab_report.csv', '06_hospital_export.json', '04_ct_report.pdf', '05_discharge_summary.pdf', '01_pathology_scanned.jpg'].map(
      (f) => join(dir, f),
    ),
  )
  await page.waitForTimeout(3500)
  await shot('upload')
  await page.unroute(`**/api/cases/${caseId}/documents`)
})

await step('review: scanned HER2 1+ with highlighted source', async () => {
  await page.goto(`${BASE}/w/cases/${caseId}/review`)
  await page.getByRole('heading', { name: 'HER2 · 1+' }).click()
  await page.waitForTimeout(1200)
  await shot('review-text')
  await page.getByRole('tab', { name: 'Page' }).click()
  await page.waitForTimeout(2000)
  await shot('review-page')
})

await step('compare HER2 and keep 2+', async () => {
  const card = page.locator('[class*=proposal-card]').filter({ hasText: 'HER2 · 1+' })
  await card.getByRole('button', { name: 'Compare' }).click()
  await page.getByText('Compare sources').waitFor()
  await page.waitForTimeout(600)
  await shot('compare')
  const col = page.locator('.ws-compare-col, [class*=compare-col]').filter({ hasText: '2026-11-21' })
  await col.getByRole('button', { name: 'Keep this one' }).click()
  await page.getByRole('button', { name: 'Yes, keep this one' }).click()
  await page.waitForTimeout(6000)
})

await step('bulk accept the exactly-read rows', async () => {
  await page.getByRole('button', { name: /^Ready/ }).click().catch(() => page.getByText('Ready', { exact: true }).click())
  await page.getByRole('button', { name: 'Confirm' }).click()
  await page.getByText(/Accept \d+ ready facts\?/).waitFor()
  await shot('bulk')
  await page.getByRole('button', { name: 'Accept all' }).click()
  await page.getByText(/Accepted \d+ · skipped 0/).waitFor({ timeout: 15000 })
})

await step('typed correction → read-back (local Qwen)', async () => {
  await page.getByText('All', { exact: true }).first().click().catch(() => {})
  await page.getByPlaceholder('Tell Athena what to change…').fill('ECOG is one, and accept the Ki-67 result')
  await page.getByRole('button', { name: 'Send' }).click()
  await page.getByText('Confirm these changes').waitFor({ timeout: 90000 })
  await page.waitForTimeout(500)
  for (const input of await page.locator('.ws-readback input[type=date]').all()) {
    await input.fill('2023-03-16')
  }
  await shot('readback')
  await page.getByRole('button', { name: /Confirm \d+ change/ }).click()
  await page.getByText(/saved|applied|Confirmed/i).first().waitFor({ timeout: 20000 })
  await page.waitForTimeout(1500)
})

await step('accept PIK3CA E542K (asks for the date)', async () => {
  await page.goto(`${BASE}/w/cases/${caseId}/review`)
  const card = page.locator('[class*=proposal-card]').filter({ hasText: 'PIK3CA' }).first()
  await card.getByRole('heading').click()
  await page.waitForTimeout(1500)
  await card.getByRole('button', { name: 'Accept' }).click()
  // The variant file has no date, so the date dialog opens straight away.
  await page.getByText('Clinical date required').waitFor({ timeout: 5000 })
  await page.locator('[role=dialog] input[type=date]').fill('2026-11-18')
  await page.getByRole('button', { name: 'Save date and accept' }).click()
  await page.waitForTimeout(3000)
})

await step('overview after review', async () => {
  await page.goto(`${BASE}/w/cases/${caseId}/overview`)
  await page.waitForTimeout(2000)
  await shot('overview')
})

await step('Ask Athena (local Qwen agent)', async () => {
  await page.goto(`${BASE}/w/cases/${caseId}/ask`)
  await page
    .getByPlaceholder('What should Athena check in documented sources?')
    .fill('What documented options exist after progression on palbociclib for PIK3CA E542K?')
  await page.getByRole('button', { name: 'Send' }).last().click()
  await page.locator('.ws-ask-cite').first().waitFor({ timeout: 180000 })
  await page.waitForTimeout(800)
  await shot('ask')
  await page.locator('.ws-ask-cite').first().click()
  await page.waitForTimeout(800)
  await shot('ask-source')
})

await step('trials and India access', async () => {
  await page.goto(`${BASE}/w/cases/${caseId}/trials`)
  await page.waitForTimeout(3000)
  await shot('trials')
  await page.getByPlaceholder('Drug name').fill('alpelisib')
  await page.getByPlaceholder('Drug name').press('Enter')
  await page.getByText(/compassionate use/i).first().waitFor({ timeout: 15000 })
  await page.getByText('Access in India').scrollIntoViewIfNeeded()
  await page.waitForTimeout(500)
  await shot('access')
})

await step('phone layout', async () => {
  const phone = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 3,
    storageState: await ctx.storageState(),
  })
  const p = await phone.newPage()
  await p.goto(`${BASE}/w/cases/${caseId}/review`)
  await p.waitForTimeout(2500)
  await p.screenshot({ path: join(OUT, 'phone-review.png') })
  await phone.close()
})

await writeFile(join(OUT, 'timings.json'), JSON.stringify({ caseId, timings }, null, 2))
await browser.close()
const failed = timings.filter((t) => !t.ok)
console.log(failed.length ? `${failed.length} step(s) failed` : 'all steps passed')
process.exit(failed.length ? 1 : 0)
