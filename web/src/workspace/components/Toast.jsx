import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { t } from '../i18n/index.js'
import { alertMeta } from '../lib/alertMeta.js'
import { Icon } from './Icon.jsx'

const ToastContext = createContext({ push: () => {} })

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])

  const dismiss = useCallback((id) => {
    setItems((prev) => prev.filter((x) => x.id !== id))
  }, [])

  const push = useCallback(
    ({ message, level = 'info', undo, durationMs }) => {
      const id = `${Date.now()}-${Math.random()}`
      const auto =
        level === 'info' || level === 'advisory'
          ? Math.max(durationMs ?? 6000, 6000)
          : null
      setItems((prev) => [...prev, { id, message, level, undo, auto }])
      return id
    },
    [],
  )

  return (
    <ToastContext.Provider value={{ push, dismiss }}>
      {children}
      <div className="ws-toast-region" aria-live="polite">
        {items.map((item) => (
          <ToastItem key={item.id} item={item} onDismiss={() => dismiss(item.id)} />
        ))}
      </div>
    </ToastContext.Provider>
  )
}

function ToastItem({ item, onDismiss }) {
  const meta = alertMeta(item.level)
  const timer = useRef(null)
  const [paused, setPaused] = useState(false)

  useEffect(() => {
    if (!item.auto || paused) return
    timer.current = setTimeout(onDismiss, item.auto)
    return () => clearTimeout(timer.current)
  }, [item.auto, paused, onDismiss])

  return (
    <div
      className={`ws-toast ${meta.className}`}
      role={item.level === 'warning' || item.level === 'caution' ? 'alert' : 'status'}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <Icon name={meta.icon} label={meta.label} />
      <span className="ws-toast__label">{meta.label}</span>
      <span className="ws-toast__msg">{item.message}</span>
      {item.undo ? (
        <button type="button" className="ws-toast__undo" onClick={() => { item.undo(); onDismiss() }}>
          {t('button.undo')}
        </button>
      ) : null}
      <button type="button" className="ws-toast__dismiss" onClick={onDismiss} aria-label={t('toast.dismiss')}>
        <Icon name="close" />
      </button>
    </div>
  )
}

export function useToast() {
  const ctx = useContext(ToastContext)
  return useMemo(
    () => ({
      toast: (message, opts) => ctx.push({ message, ...opts }),
      undoable: (message, undo, opts) => ctx.push({ message, undo, ...opts }),
    }),
    [ctx],
  )
}