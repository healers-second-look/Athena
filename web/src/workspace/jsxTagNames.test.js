import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// React renders a lowercase tag such as <motionDiv> as an unknown HTML element
// instead of calling the function of that name. Keep them out of the workspace.
const ROOT = dirname(fileURLToPath(import.meta.url))

function jsxFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return jsxFiles(path)
    return path.endsWith('.jsx') ? [path] : []
  })
}

describe('JSX tag names', () => {
  it('uses no lowercase camelCase component tags', () => {
    const offenders = []
    for (const file of jsxFiles(ROOT)) {
      const src = readFileSync(file, 'utf8')
      for (const m of src.matchAll(/<([a-z]+[A-Z]\w*)[\s>/]/g)) {
        offenders.push(`${file.slice(ROOT.length + 1)}: <${m[1]}>`)
      }
    }
    expect(offenders).toEqual([])
  })
})
