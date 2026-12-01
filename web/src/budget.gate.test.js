import { execSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const WEB_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

describe('workspace performance budget gate', () => {
  it('dist bundle stays within docs/performance-budget.md limits', () => {
    const dist = join(WEB_ROOT, 'dist')
    if (!existsSync(dist)) {
      execSync('npm run build', { cwd: WEB_ROOT, stdio: 'pipe', env: process.env })
    }
    execSync('node scripts/check-budget.mjs', { cwd: WEB_ROOT, stdio: 'pipe' })
  }, 120_000)
})