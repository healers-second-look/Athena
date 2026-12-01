import { useEffect, useRef, useState } from 'react'
import { usePersistentState } from '../hooks/usePersistentState.js'

export function SplitPane({ left, right, storageKey = 'ws-split' }) {
  const [pct, setPct] = usePersistentState(storageKey, 40)
  const dragging = useRef(false)

  useEffect(() => {
    const onMove = (e) => {
      if (!dragging.current) return
      const w = window.innerWidth
      setPct(Math.min(70, Math.max(20, (e.clientX / w) * 100)))
    }
    const onUp = () => {
      dragging.current = false
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
  }, [setPct])

  const resizeKeys = (e) => {
    if (e.key === 'ArrowLeft') setPct((p) => Math.max(20, p - 2))
    if (e.key === 'ArrowRight') setPct((p) => Math.min(70, p + 2))
  }

  return (
    <div className="ws-split">
      <div className="ws-split__left" style={{ flexBasis: `${pct}%` }}>
        {left}
      </div>
      <div
        className="ws-split__sep"
        role="separator"
        aria-orientation="vertical"
        tabIndex={0}
        onPointerDown={() => {
          dragging.current = true
        }}
        onKeyDown={resizeKeys}
      />
      <div className="ws-split__right">{right}</div>
    </div>
  )
}