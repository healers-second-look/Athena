import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { FilterChips } from '../components/Chip.jsx'
import { Icon } from '../components/Icon.jsx'
import { Skeleton } from '../components/Skeleton.jsx'
import { EmptyState } from '../components/EmptyState.jsx'
import { Alert } from '../components/Alert.jsx'
import { usePersistentState } from '../hooks/usePersistentState.js'
import { useAnimatedPresence } from '../hooks/useAnimatedPresence.js'
import { registerCommand } from '../components/CommandPalette.jsx'
import { t } from '../i18n/index.js'
import { formatRelative } from '../lib/time.js'
import { displayCount, formatPatientSubtitle } from '../lib/format.js'
import { useCases } from '../data/useResource.js'
import { NewPatientPanel } from './NewPatientPanel.jsx'

function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms)
    return () => clearTimeout(id)
  }, [value, ms])
  return v
}

export function PatientsScreen() {
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const debouncedQ = useDebounced(query, 200)
  const [filter, setFilter] = useState('all')
  const [cursor, setCursor] = useState(null)
  const [items, setItems] = useState([])
  const [newOpen, setNewOpen] = useState(false)
  const [recent, setRecent] = usePersistentState('ws-recent-searches', [])
  const searchRef = useRef(null)
  const skipFilterReset = useRef(true)
  const [focusIdx, setFocusIdx] = useState(-1)

  const { data, loading, error, alertLevel, revalidate } = useCases({
    q: debouncedQ,
    filter,
    cursor,
    limit: 20,
  })

  useEffect(() => {
    if (!data?.items) return
    setItems((prev) => (cursor ? [...prev, ...data.items] : data.items))
  }, [data, cursor])

  useEffect(() => {
    if (skipFilterReset.current) {
      skipFilterReset.current = false
      return
    }
    setItems([])
    setCursor(null)
  }, [debouncedQ, filter])

  useEffect(() => {
    if (debouncedQ.trim()) {
      setRecent((prev) => [debouncedQ.trim(), ...prev.filter((x) => x !== debouncedQ.trim())].slice(0, 8))
    }
  }, [debouncedQ, setRecent])

  const chips = useMemo(() => {
    const all = items.length
    const needs = items.filter((c) => c.needs_review).length
    const changes = items.filter((c) => (c.counts?.unseen_changes || 0) > 0).length
    return [
      { id: 'all', label: t('patients.filter.all'), count: all },
      { id: 'needs_review', label: t('patients.filter.needsReview'), count: needs },
      { id: 'new_changes', label: t('patients.filter.newChanges'), count: changes },
    ]
  }, [items])

  useEffect(() => {
    registerCommand('new-patient', {
      id: 'new-patient',
      title: t('patients.newButton'),
      run: () => setNewOpen(true),
    })
    registerCommand('focus-search', {
      id: 'focus-search',
      title: t('patients.focusSearch'),
      keywords: '/',
      run: () => searchRef.current?.focus(),
    })
  }, [])

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === '/' && document.activeElement?.tagName !== 'INPUT') {
        e.preventDefault()
        searchRef.current?.focus()
      }
      if (e.key === 'ArrowDown') {
        setFocusIdx((i) => Math.min(i + 1, items.length - 1))
      }
      if (e.key === 'ArrowUp') {
        setFocusIdx((i) => Math.max(i - 1, 0))
      }
      if (e.key === 'Enter' && focusIdx >= 0 && items[focusIdx]) {
        navigate(`/w/cases/${items[focusIdx].id}`)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [focusIdx, items, navigate])

  const empty = !loading && items.length === 0
  const presence = useAnimatedPresence(!loading && items.length > 0)

  return (
    <div className="ws-patients" data-testid="patients-screen">
      <header className="ws-patients__header">
        <h1 className="ws-serif">{t('patients.title')}</h1>
        <Button variant="primary" onClick={() => setNewOpen(true)}>
          {t('patients.newButton')}
        </Button>
      </header>

      <div className="ws-patients__search">
        <input
          ref={searchRef}
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t('patients.searchPlaceholder')}
          aria-label={t('patients.searchPlaceholder')}
        />
        {recent.length > 0 ? (
          <div className="ws-patients__recent">
            {recent.map((r) => (
              <button key={r} type="button" className="ws-chip" onClick={() => setQuery(r)}>
                {r}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <FilterChips options={chips} value={filter} onChange={setFilter} />

      {error ? <Alert level={alertLevel || 'caution'}>{error.message}</Alert> : null}

      {loading && items.length === 0 ? (
        <div className="ws-patients__grid">
          <Skeleton className="ws-patient-card-skeleton" />
          <Skeleton className="ws-patient-card-skeleton" />
        </div>
      ) : null}

      {empty ? (
        <div className="ws-patients__empty">
          <EmptyState message={debouncedQ ? t('patients.emptySearch') : t('patients.empty')} icon="groups" />
          {!debouncedQ ? (
            <Button variant="primary" onClick={() => setNewOpen(true)}>
              {t('patients.emptyAction')}
            </Button>
          ) : null}
        </div>
      ) : (
        <div className={`ws-patients__grid ${presence.className}`}>
          {items.map((c, idx) => (
            <Card
              key={c.id}
              className={`ws-patient-card ${focusIdx === idx ? 'ws-patient-card--focus' : ''}`}
              onClick={() => navigate(`/w/cases/${c.id}`)}
              style={{ animationDelay: `${Math.min(idx, 8) * 30}ms` }}
            >
              <div className="ws-patient-card__label ws-serif">{c.label}</div>
              <div className="ws-muted ws-patient-card__meta">
                {formatPatientSubtitle(c.cancer_type, c.stage, c.age_years)}
              </div>
              <div className="ws-patient-card__counts">
                {(c.counts?.pending_proposals || 0) > 0 ? (
                  <span className="ws-pill ws-pill--neutral">
                    {t('patients.reviewCount', { count: displayCount(c.counts.pending_proposals) })}
                  </span>
                ) : null}
                {(c.counts?.conflicts || 0) > 0 ? (
                  <span className="ws-pill ws-pill--caution">
                    <Icon name="warning" className="ws-pill__icon" />
                    {t('patients.conflictCount', { count: c.counts.conflicts })}
                  </span>
                ) : null}
                {(c.counts?.unseen_changes || 0) > 0 ? (
                  <span className="ws-pill ws-pill--info">
                    <Icon name="info" className="ws-pill__icon" />
                    {t('patients.newCount', { count: displayCount(c.counts.unseen_changes) })}
                  </span>
                ) : null}
              </div>
              <div className="ws-muted ws-patient-card__activity">
                {t('patients.lastActivity', { when: formatRelative(c.last_activity_at) })}
              </div>
            </Card>
          ))}
        </div>
      )}

      {data?.next_cursor ? (
        <div className="ws-patients__more">
          <Button
            variant="secondary"
            onClick={() => {
              setCursor(data.next_cursor)
              revalidate({ force: true })
            }}
          >
            {t('patients.loadMore')}
          </Button>
        </div>
      ) : null}

      <NewPatientPanel open={newOpen} onClose={() => setNewOpen(false)} />
    </div>
  )
}