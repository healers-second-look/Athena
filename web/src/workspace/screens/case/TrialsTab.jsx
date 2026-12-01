import { useMemo, useState } from 'react'
import { Alert } from '../../components/Alert.jsx'
import { Badge } from '../../components/Badge.jsx'
import { Button } from '../../components/Button.jsx'
import { Card } from '../../components/Card.jsx'
import { EmptyState } from '../../components/EmptyState.jsx'
import { FilterChips } from '../../components/Chip.jsx'
import { Icon } from '../../components/Icon.jsx'
import { IconButton } from '../../components/IconButton.jsx'
import { Tooltip } from '../../components/Tooltip.jsx'
import { useAccessPathways, useTrials } from '../../data/useResource.js'
import { t } from '../../i18n/index.js'
import { useAskContext } from '../../ask/AskContext.jsx'
import { collectCaseDrugs, trialClinicalTrialsUrl } from '../../ask/askUtils.js'

const BUCKETS = ['highly_compatible', 'needs_verification', 'probably_incompatible']

function bucketBadgeClass(bucket) {
  if (bucket === 'probably_incompatible') return 'ws-badge--caution'
  return 'ws-badge--neutral'
}

function ReasonRow({ text }) {
  // Neutral marker: the API returns matched criterion text, not a per-criterion
  // met / not-met outcome, so no tick or cross is implied here.
  return (
    <li className="ws-trial-reason">
      <Icon name="chevron_right" className="ws-trial-reason__icon" />
      <span>{text}</span>
    </li>
  )
}

function TrialCard({ trial, onAsk }) {
  const url = trial.url || trialClinicalTrialsUrl(trial.trial_id)
  const reasons = (trial.reasons || []).slice(0, 5)
  return (
    <Card className="ws-trial-card">
      <div className="ws-trial-card__head">
        <div>
          {url ? (
            <a href={url} target="_blank" rel="noopener noreferrer" className="ws-link ws-trial-card__id">
              {trial.trial_id}
            </a>
          ) : (
            <span className="ws-trial-card__id">{trial.trial_id}</span>
          )}
          {trial.title ? <h3 className="ws-serif">{trial.title}</h3> : null}
        </div>
        <IconButton label={t('ask.aboutThis')} onClick={() => onAsk(trial)} icon="chat" />
      </div>
      <div className="ws-trial-card__badges">
        {trial.phase ? <Badge>{trial.phase}</Badge> : null}
        {trial.status ? <Badge className="ws-badge--neutral">{trial.status}</Badge> : null}
        <Badge className={bucketBadgeClass(trial.bucket)}>{t(`trials.bucket.${trial.bucket}`)}</Badge>
      </div>
      {reasons.length ? (
        <ul className="ws-trial-reasons">
          {reasons.map((r) => (
            <ReasonRow key={r} text={r} />
          ))}
        </ul>
      ) : null}
    </Card>
  )
}

function AccessPathwaysSection({ summary }) {
  const [query, setQuery] = useState('')
  const [activeDrug, setActiveDrug] = useState('')
  const suggestions = useMemo(() => collectCaseDrugs(summary, {}), [summary])
  const { data, loading, error } = useAccessPathways(activeDrug)

  const emptyKey = data?.empty_reason ? `trials.access.empty.${data.empty_reason}` : null
  // Unknown backend reasons fall back to plain wording rather than raw strings.
  const emptyMsg = emptyKey && t(emptyKey) !== emptyKey ? t(emptyKey) : null

  return (
    <section className="ws-access-pathways">
      <h2 className="ws-serif">{t('trials.access.title')}</h2>
      <p className="ws-muted">{t('trials.access.hint')}</p>
      <form
        className="ws-access-pathways__search"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          if (query.trim()) setActiveDrug(query.trim())
        }}
      >
        <input
          type="search"
          className="ws-input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t('trials.access.placeholder')}
          list="ws-access-drugs"
        />
        <datalist id="ws-access-drugs">
          {suggestions.map((d) => (
            <option key={d} value={d} />
          ))}
        </datalist>
        <Button type="submit" variant="secondary" disabled={!query.trim()}>
          {t('trials.access.search')}
        </Button>
      </form>
      {error ? <Alert level="caution">{error.message}</Alert> : null}
      {loading ? <p className="ws-muted">{t('trials.access.loading')}</p> : null}
      {!loading && activeDrug && data?.items?.length === 0 ? (
        <EmptyState message={emptyMsg || t('trials.access.none')} icon="search" />
      ) : null}
      <ul className="ws-access-list">
        {(data?.items || []).map((item) => (
          <li key={item.pathway_id}>
            <Card className="ws-access-card">
              <h3>{item.resolved_drug_name || activeDrug}</h3>
              <p className="ws-muted">{t('trials.access.type', { type: String(item.pathway_type || '').replaceAll('_', ' '), instrument: item.instrument })}</p>
              <div className="ws-trial-card__badges">
                {item.review_status !== 'reviewed' ? (
                  <Badge className="ws-badge--caution">{t('trials.access.unreviewed')}</Badge>
                ) : null}
                {item.precedent_strength ? (
                  <Badge className="ws-badge--neutral">
                    {t(`trials.access.precedent.${item.precedent_strength}`)}
                  </Badge>
                ) : null}
              </div>
              <p>{item.description}</p>
              {item.source_url ? (
                <a href={item.source_url} target="_blank" rel="noopener noreferrer" className="ws-link">
                  {t('trials.access.source')}
                </a>
              ) : null}
            </Card>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function TrialsTab({ caseId, summary }) {
  const { openAsk } = useAskContext()
  const { data, loading, error, alertLevel } = useTrials(caseId)
  const [bucket, setBucket] = useState('all')
  const items = data?.items || []
  const counts = useMemo(() => {
    const c = { all: items.length }
    for (const b of BUCKETS) c[b] = items.filter((i) => i.bucket === b).length
    return c
  }, [items])

  const filtered = bucket === 'all' ? items : items.filter((i) => i.bucket === bucket)

  const emptyKey = data?.empty_reason ? `trials.empty.${data.empty_reason}` : null
  // Unknown backend reasons fall back to plain wording rather than raw strings.
  const emptyMsg = emptyKey && t(emptyKey) !== emptyKey ? t(emptyKey) : null

  const graphDown = data?.empty_reason === 'graph unavailable'

  const onAskTrial = (trial) => {
    const ecog = summary?.current_state?.performance_status
    const ecogText = ecog ? `${ecog.scale} ${ecog.value}` : t('case.strip.notRecorded')
    const prior = (summary?.current_state?.treatments || []).map((x) => x.regimen).filter(Boolean).join(', ')
    openAsk({
      question: t('ask.aboutTrial', {
        trialId: trial.trial_id,
        ecog: ecogText,
        prior: prior || t('case.strip.notRecorded'),
      }),
      mode: 'rail',
    })
  }

  return (
    <div className="ws-trials">
      <header className="ws-trials__head">
        <h1 className="ws-serif">{t('case.tabs.trials')}</h1>
        <p className="ws-muted">{t('trials.intro')}</p>
        <FilterChips
          value={bucket}
          onChange={(v) => setBucket(v || 'all')}
          options={[
            { id: 'all', label: t('trials.filter.all', { count: counts.all }) },
            ...BUCKETS.map((b) => ({
              id: b,
              label: (
                <span className="ws-trial-chip">
                  {t(`trials.filter.${b}`, { count: counts[b] || 0 })}
                  <Tooltip label={t(`trials.bucketHelp.${b}`)}>
                    <Icon name="info" className="ws-trial-chip__info" />
                  </Tooltip>
                </span>
              ),
            })),
          ]}
        />
      </header>

      {error ? <Alert level={alertLevel || 'caution'}>{error.message}</Alert> : null}
      {graphDown ? <Alert level="info">{t('trials.graphDown')}</Alert> : null}
      {loading ? <p className="ws-muted">{t('trials.loading')}</p> : null}
      {!loading && filtered.length === 0 ? (
        <EmptyState message={emptyMsg || t('trials.emptyDefault')} icon="science" />
      ) : null}
      <div className="ws-trial-grid">
        {filtered.map((trial) => (
          <TrialCard key={trial.trial_id} trial={trial} onAsk={onAskTrial} />
        ))}
      </div>
      <AccessPathwaysSection summary={summary} />
    </div>
  )
}