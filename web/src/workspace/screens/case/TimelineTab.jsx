import { useMemo, useState } from 'react'
import { FilterChips } from '../../components/Chip.jsx'
import { Skeleton } from '../../components/Skeleton.jsx'
import { EmptyState } from '../../components/EmptyState.jsx'
import { Icon } from '../../components/Icon.jsx'
import { t } from '../../i18n/index.js'

function monthKey(iso) {
  const d = new Date(iso)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function monthLabel(key) {
  const [y, m] = key.split('-')
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
}

export function TimelineTab({ bundle, loading }) {
  const events = bundle?.events || []
  const types = useMemo(() => [...new Set(events.map((e) => e.category || e.event_type || 'other'))], [events])
  const [filter, setFilter] = useState('all')

  const filtered = filter === 'all' ? events : events.filter((e) => (e.category || e.event_type) === filter)
  const byMonth = useMemo(() => {
    const map = new Map()
    for (const e of filtered) {
      const key = monthKey(e.date || e.occurred_at || e.start_date || Date.now())
      if (!map.has(key)) map.set(key, [])
      map.get(key).push(e)
    }
    return [...map.entries()].sort((a, b) => b[0].localeCompare(a[0]))
  }, [filtered])

  if (loading) {
    return (
      <div className="ws-timeline">
        <Skeleton className="ws-patient-card-skeleton" />
        <Skeleton className="ws-patient-card-skeleton" />
      </div>
    )
  }
  if (!events.length) return <EmptyState message={t('timeline.empty')} icon="timeline" />

  const options = [
    { id: 'all', label: t('timeline.filterAll'), count: events.length },
    ...types.map((type) => ({
      id: type,
      label: type,
      count: events.filter((e) => (e.category || e.event_type) === type).length,
    })),
  ]

  return (
    <div className="ws-timeline">
      <FilterChips options={options} value={filter} onChange={setFilter} />
      {byMonth.map(([key, rows]) => (
        <section key={key} className="ws-timeline__month">
          <h3 className="ws-serif">{monthLabel(key)}</h3>
          <ol className="ws-timeline__list">
            {rows.map((e, i) => (
              <li key={`${key}-${i}`}>
                <Icon name="event" className="ws-timeline__icon" label={e.category || e.event_type} />
                <div>
                  <div className="ws-timeline__title">{e.label || e.title || e.event_type || e.category}</div>
                  <div className="ws-muted ws-timeline__date">
                    {e.date || e.occurred_at || e.start_date || ''}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  )
}