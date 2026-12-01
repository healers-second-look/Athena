import { useCallback, useEffect, useState } from 'react'

const registry = new Map()

export function registerShortcut(id, meta) {
  registry.set(id, meta)
}

export function unregisterShortcut(id) {
  registry.delete(id)
}

function isTypingTarget(el) {
  if (!el) return false
  const tag = el.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable
}

export function useShortcuts() {
  const [helpOpen, setHelpOpen] = useState(false)

  const listShortcuts = useCallback(() => [...registry.values()], [])

  useEffect(() => {
    const onKey = (e) => {
      if (isTypingTarget(document.activeElement)) return
      if (e.key === '?') {
        e.preventDefault()
        setHelpOpen(true)
        return
      }
      for (const meta of registry.values()) {
        if (meta.match(e)) {
          e.preventDefault()
          meta.run()
          break
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return { helpOpen, setHelpOpen, listShortcuts }
}