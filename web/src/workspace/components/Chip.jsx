export function Chip({ label, count, selected, onSelect, id }) {
  return (
    <button
      type="button"
      id={id}
      className={`ws-chip ${selected ? 'ws-chip--selected' : ''}`}
      aria-pressed={selected}
      onClick={() => onSelect?.(id)}
    >
      <span>{label}</span>
      {count != null ? <span className="ws-chip__count" aria-label={`${count}`}>{count}</span> : null}
    </button>
  )
}

export function FilterChips({ options, value, onChange, multi = false }) {
  const selectedSet = new Set(multi ? value || [] : value ? [value] : [])

  const toggle = (id) => {
    if (multi) {
      const next = new Set(selectedSet)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      onChange([...next])
    } else {
      onChange(selectedSet.has(id) ? null : id)
    }
  }

  return (
    <div className="ws-filter-chips" role="group">
      <div className="ws-filter-chips__fade ws-filter-chips__fade--left" aria-hidden />
      <div className="ws-filter-chips__scroll">
        {options.map((opt) => (
          <Chip
            key={opt.id}
            id={opt.id}
            label={opt.label}
            count={opt.count}
            selected={selectedSet.has(opt.id)}
            onSelect={toggle}
          />
        ))}
      </div>
      <div className="ws-filter-chips__fade ws-filter-chips__fade--right" aria-hidden />
    </div>
  )
}