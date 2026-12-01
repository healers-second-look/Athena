import { useEffect, useRef, useState } from 'react'

export function Badge({ children, className = '' }) {
  return <span className={`ws-badge ${className}`}>{children}</span>
}

export function CountBadge({ value, className = '' }) {
  const [display, setDisplay] = useState(value)
  const prev = useRef(value)

  useEffect(() => {
    const from = prev.current
    const to = value
    prev.current = value
    if (from === to) return
    const steps = 8
    let i = 0
    const id = setInterval(() => {
      i += 1
      const t = i / steps
      setDisplay(Math.round(from + (to - from) * t))
      if (i >= steps) clearInterval(id)
    }, 20)
    return () => clearInterval(id)
  }, [value])

  return (
    <span className={`ws-count-badge ${className}`} aria-live="polite">
      {display}
    </span>
  )
}