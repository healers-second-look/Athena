import { useEffect, useMemo, useState } from 'react'
import { http } from '../api/http.js'
import { t } from '../i18n/index.js'
import { registerShortcut, unregisterShortcut } from '../hooks/useShortcuts.js'

const commands = new Map()

export function registerCommand(id, cmd) {
  commands.set(id, cmd)
}

export function unregisterCommand(id) {
  commands.delete(id)
}

function fuzzyScore(q, text) {
  if (!q) return 1
  const s = text.toLowerCase()
  const needle = q.toLowerCase()
  if (s.includes(needle)) return 2
  let j = 0
  for (const c of needle) {
    j = s.indexOf(c, j)
    if (j === -1) return 0
    j += 1
  }
  return 1
}

export function CommandPalette({ open, onClose }) {
  const [query, setQuery] = useState('')
  const [patients, setPatients] = useState([])

  useEffect(() => {
    if (!open || query.trim().length < 2) {
      setPatients([])
      return
    }
    const id = setTimeout(() => {
      http
        .get(`/api/cases?q=${encodeURIComponent(query.trim())}&limit=8`)
        .then((data) => setPatients(data?.items || []))
        .catch(() => setPatients([]))
    }, 180)
    return () => clearTimeout(id)
  }, [query, open])

  const list = useMemo(() => {
    const all = [...commands.values()]
    const scored = all
      .map((c) => ({ ...c, score: fuzzyScore(query, `${c.title} ${c.keywords || ''}`), kind: 'cmd' }))
      .filter((c) => c.score > 0)
    const patientRows = patients.map((p) => ({
      id: `patient-${p.id}`,
      title: t('command.openPatient', { label: p.label }),
      score: 3,
      kind: 'patient',
      run: () => {
        window.location.href = `/w/cases/${p.id}`
      },
    }))
    return [...patientRows, ...scored].sort((a, b) => b.score - a.score)
  }, [query, patients])

  useEffect(() => {
    registerShortcut('command-palette', {
      match: (e) => (e.metaKey || e.ctrlKey) && e.key === 'k',
      run: () => {},
    })
    return () => unregisterShortcut('command-palette')
  }, [])

  useEffect(() => {
    if (!open) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  useEffect(() => {
    if (!open) setQuery('')
  }, [open])

  if (!open) return null

  return (
    <div className="ws-cmd-backdrop" onClick={onClose}>
      <div className="ws-cmd" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <input
          className="ws-cmd__input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t('commandPalette.placeholder')}
          autoFocus
        />
        <ul className="ws-cmd__list">
          {list.length === 0 ? <li className="ws-muted">{t('commandPalette.empty')}</li> : null}
          {list.map((cmd) => (
            <li key={cmd.id}>
              <button
                type="button"
                onClick={() => {
                  cmd.run()
                  onClose()
                }}
              >
                {cmd.title}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

export function useCommandPaletteToggle() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return [open, setOpen]
}