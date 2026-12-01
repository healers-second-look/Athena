import { useId, useState } from 'react'

export function Tabs({ tabs, defaultId }) {
  const base = useId()
  const [active, setActive] = useState(defaultId || tabs[0]?.id)

  const onKey = (e, idx) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault()
      const next = tabs[(idx + 1) % tabs.length]
      setActive(next.id)
      document.getElementById(`${base}-${next.id}`)?.focus()
    }
    if (e.key === 'ArrowLeft') {
      e.preventDefault()
      const next = tabs[(idx - 1 + tabs.length) % tabs.length]
      setActive(next.id)
      document.getElementById(`${base}-${next.id}`)?.focus()
    }
  }

  const current = tabs.find((t) => t.id === active)

  return (
    <div className="ws-tabs">
      <div role="tablist" className="ws-tabs__list">
        {tabs.map((tab, idx) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`${base}-${tab.id}`}
            aria-selected={active === tab.id}
            aria-controls={`${base}-panel-${tab.id}`}
            tabIndex={active === tab.id ? 0 : -1}
            className={`ws-tabs__tab ${active === tab.id ? 'ws-tabs__tab--active' : ''}`}
            onClick={() => setActive(tab.id)}
            onKeyDown={(e) => onKey(e, idx)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`${base}-panel-${current?.id}`}
        aria-labelledby={`${base}-${current?.id}`}
        className="ws-tabs__panel"
      >
        {current?.content}
      </div>
    </div>
  )
}