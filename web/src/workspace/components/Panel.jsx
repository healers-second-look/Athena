import { useEffect, useRef, useState } from 'react'
import { useMediaQuery } from '../hooks/useMediaQuery.js'
import { t } from '../i18n/index.js'
import { Icon } from './Icon.jsx'

export function BottomSheet(props) {
  return <Panel {...props} />
}

export function Drawer(props) {
  return <Panel {...props} />
}

export function Panel({ open, onClose, title, children }) {
  const compact = useMediaQuery('(max-width: 900px)')
  const dragY = useRef(0)
  const [offset, setOffset] = useState(0)

  useEffect(() => {
    if (!open) return
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = prev
    }
  }, [open])

  if (!open) return null

  const onPointerDown = (e) => {
    dragY.current = e.clientY
  }
  const onPointerMove = (e) => {
    if (!dragY.current) return
    const dy = Math.max(0, e.clientY - dragY.current)
    setOffset(dy)
  }
  const onPointerUp = () => {
    if (offset > 80) onClose()
    setOffset(0)
    dragY.current = 0
  }

  return (
    <div className="ws-panel-backdrop" onClick={onClose}>
      <aside
        className={compact ? 'ws-bottom-sheet' : 'ws-drawer'}
        style={compact ? { transform: `translateY(${offset}px)` } : undefined}
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        {compact ? (
          <div
            className="ws-bottom-sheet__handle"
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
          />
        ) : null}
        <header className="ws-panel__head">
          <h2>{title}</h2>
          <button type="button" aria-label={t('button.close')} onClick={onClose}>
            <Icon name="close" />
          </button>
        </header>
        <div className="ws-panel__body">{children}</div>
      </aside>
    </div>
  )
}