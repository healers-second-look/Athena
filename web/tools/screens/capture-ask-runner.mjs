
import { chromium } from 'playwright'
const auth = {"cookie":"athena_session=7xAdY11elThMiqRwz4JhTWoKDkTnwXf_fJek_zBdSJA","csrf":"108f9c5935446cda1af31f5ce9340e3a733058cccfff63e8fe62142d31d5e06d"}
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
