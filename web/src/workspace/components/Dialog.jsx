import { useEffect, useRef } from 'react'
import { t } from '../i18n/index.js'
import { Button } from './Button.jsx'

function trapFocus(container, evt) {
  const focusable = container.querySelectorAll(
    'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
  )
  if (!focusable.length) return
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (evt.shiftKey && document.activeElement === first) {
    evt.preventDefault()
    last.focus()
  } else if (!evt.shiftKey && document.activeElement === last) {
    evt.preventDefault()
    first.focus()
  }
}

export function Dialog({
  open,
  title,
  body,
  children,
  onConfirm,
  onCancel,
  confirmLabel,
  cancelLabel,
}) {
  const ref = useRef(null)
  const restore = useRef(null)

  useEffect(() => {
    if (!open) return
    restore.current = document.activeElement
    const el = ref.current
    el?.querySelector('button')?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') onCancel?.()
      if (e.key === 'Tab' && ref.current) trapFocus(ref.current, e)
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      restore.current?.focus?.()
    }
  }, [open, onCancel])

  if (!open) return null

  return (
    <div className="ws-dialog-backdrop" role="presentation" onClick={onCancel}>
      <div
        className="ws-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="ws-dialog-title"
        ref={ref}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="ws-dialog-title">{title}</h2>
        {children || (body ? <p className="ws-muted">{body}</p> : null)}
        <div className="ws-dialog__actions">
          <Button variant="ghost" onClick={onCancel} type="button">
            {cancelLabel || t('button.cancel')}
          </Button>
          <Button variant="primary" onClick={onConfirm} type="button">
            {confirmLabel || t('button.confirm')}
          </Button>
        </div>
      </div>
    </div>
  )
}