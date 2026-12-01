
import { chromium } from 'playwright'
const auth = {"cookie":"athena_session=WFm0F-yacK74EHquwE8LwnIWpAHlT3hsYPal2rJd6B8","csrf":"3979fb27b477e2f4ea95857f9d55fd11ee82120a0d92800ab1e4bf4a54d3a003"}
const BASE = "http://127.0.0.1:5173"
const OUT = "/Users/trickyoutlaw/.swarm/worktrees/ui-integration/cursor-20261201-235137/web/.screens"
const caseId = "a9441538-e319-4f43-b735-279e135da96c"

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
