#!/usr/bin/env node
import { gzipSync } from 'node:zlib'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const DIST = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist')

const WORKSPACE = {
  initialJs: 300 * 1024,
  lazyChunkJs: 150 * 1024,
  cssTotal: 60 * 1024,
}

function walk(dir) {
  const out = []
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else out.push(full)
  }
  return out
}

let files
try {
  files = walk(DIST)
} catch {
  console.error('No dist/ — run `npm run build` first.')
  process.exit(2)
}

const jsFiles = []
let cssTotal = 0
for (const file of files) {
  if (file.endsWith('.css')) {
    cssTotal += gzipSync(readFileSync(file), { level: 9 }).length
  } else if (file.endsWith('.js')) {
    const size = gzipSync(readFileSync(file), { level: 9 }).length
    const rel = file.slice(DIST.length + 1)
    jsFiles.push({ rel, size })
  }
}

jsFiles.sort((a, b) => b.size - a.size)
for (const { rel, size } of jsFiles) {
  console.log(`  ${String(size).padStart(7)} B gz  js   ${rel}`)
}

console.log(`       ${String(cssTotal).padStart(7)} B gz  css  (total)`)

const vendor = jsFiles.find((f) => f.rel.includes('vendor'))
const entry = jsFiles.find((f) => /index-.*\.js$/.test(f.rel)) || jsFiles.find((f) => !f.rel.includes('vendor'))
const lazyChunks = jsFiles.filter((f) => f !== vendor && f !== entry)

let failed = false

const initial = (entry?.size || 0) + (vendor?.size || 0)
const initialVerdict = initial <= WORKSPACE.initialJs ? 'OK  ' : 'OVER'
console.log(
  `${initialVerdict} WORKSPACE initial JS (entry+vendor): ${initial} B gzipped of ${WORKSPACE.initialJs} B (${Math.round((initial / WORKSPACE.initialJs) * 100)}%)`,
)
if (initial > WORKSPACE.initialJs) failed = true

for (const chunk of lazyChunks) {
  const ok = chunk.size <= WORKSPACE.lazyChunkJs
  console.log(
    `${ok ? 'OK  ' : 'OVER'} lazy chunk ${chunk.rel}: ${chunk.size} B gzipped of ${WORKSPACE.lazyChunkJs} B`,
  )
  if (!ok) failed = true
}

const cssVerdict = cssTotal <= WORKSPACE.cssTotal ? 'OK  ' : 'OVER'
console.log(
  `${cssVerdict} WORKSPACE CSS total: ${cssTotal} B gzipped of ${WORKSPACE.cssTotal} B (${Math.round((cssTotal / WORKSPACE.cssTotal) * 100)}%)`,
)
if (cssTotal > WORKSPACE.cssTotal) failed = true

if (failed) {
  console.error('\nWorkspace budget exceeded — see docs/performance-budget.md.')
  process.exit(1)
}