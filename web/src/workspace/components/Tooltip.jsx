import { useId, useState } from 'react'

export function Tooltip({ label, children }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  return (
    <span
      className="ws-tooltip-wrap"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      <span aria-describedby={open ? id : undefined}>{children}</span>
      {open ? (
        <span id={id} role="tooltip" className="ws-tooltip">
          {label}
        </span>
      ) : null}
    </span>
  )
}