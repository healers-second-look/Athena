import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon } from '../../components/Icon.jsx'
import { Tooltip } from '../../components/Tooltip.jsx'
import { useMediaQuery } from '../../hooks/useMediaQuery.js'
import { displayCount } from '../../lib/format.js'
import { t } from '../../i18n/index.js'

function notRecorded() {
  return <span className="ws-strip-muted">{t('case.strip.notRecorded')}</span>
}

function StripCol({ label, children, className = '', testId }) {
  return (
    <div className={`ws-case-strip__col ${className}`} data-testid={testId}>
      <div className="ws-case-strip__label">{label}</div>
      <div className="ws-case-strip__value">{children}</div>
    </div>
  )
}

function Ellipsis({ text }) {
  if (!text) return notRecorded()
  return (
    <Tooltip label={text}>
      <span className="ws-ellipsis">{text}</span>
    </Tooltip>
  )
}

export function CaseStrip({ caseId, summary, counts }) {
  const phone = useMediaQuery('(max-width: 900px)')
  const [expanded, setExpanded] = useState(false)
  const cs = summary?.current_state || {}
  const alts = cs.alterations || []
  const molecular =
    alts.length === 0
      ? null
      : `${alts
          .slice(0, 2)
          .map((a) => `${a.gene} ${a.variant}`)
          .join(' · ')}${alts.length > 2 ? ` +${alts.length - 2}` : ''}`
  const started = [...(cs.treatments || [])].reverse().find((x) => x.action === 'started')
  const ecog =
    cs.performance_status != null ? `${cs.performance_status.scale} ${cs.performance_status.value}` : null
  const openQ = summary?.open_questions?.[0]
  const pending = counts?.pending || 0
  const conflicts = counts?.conflicts || 0

  const compact = phone && !expanded

  if (compact) {
    return (
      <div className="ws-case-strip ws-case-strip--compact" role="region" aria-label={t('case.strip.region')}>
        <div className="ws-case-strip__compact-line">
          <span className="ws-case-strip__patient ws-serif">{summary?.label}</span>
          <span className="ws-strip-muted">
            {summary?.cancer_type}
            {summary?.stage ? ` · ${summary.stage}` : ''}
          </span>
        </div>
        <button type="button" className="ws-btn ws-btn--ghost ws-btn--sm" onClick={() => setExpanded(true)}>
          {t('case.strip.details')}
        </button>
      </div>
    )
  }

  return (
    <div
      className={`ws-case-strip ${phone ? 'ws-case-strip--scroll' : ''}`}
      role="region"
      aria-label={t('case.strip.region')}
    >
      {phone ? (
        <button type="button" className="ws-case-strip__collapse" onClick={() => setExpanded(false)}>
          {t('case.strip.hideDetails')}
        </button>
      ) : null}
      <StripCol label={t('case.strip.patient')} testId="strip-label">
        <span className="ws-case-strip__patient ws-serif">{summary?.label || notRecorded()}</span>
      </StripCol>
      <StripCol label={t('case.strip.cancerStage')}>
        <Ellipsis
          text={
            summary?.cancer_type
              ? `${summary.cancer_type}${summary.stage ? ` · ${summary.stage}` : ''}`
              : ''
          }
        />
      </StripCol>
      <StripCol label={t('case.strip.molecular')}>
        <Ellipsis text={molecular} />
      </StripCol>
      <StripCol label={t('case.strip.currentLine')}>
        <Ellipsis text={started?.regimen} />
      </StripCol>
      <StripCol label={t('case.strip.ecog')}>
        <Ellipsis text={ecog} />
      </StripCol>
      <StripCol label={t('case.strip.openQuestion')} className="ws-case-strip__col--flex">
        <Ellipsis text={openQ} />
      </StripCol>
      <Link to={`/w/cases/${caseId}/review`} className="ws-case-strip__col ws-case-strip__review">
        <div className="ws-case-strip__label">{t('case.strip.review')}</div>
        <div className="ws-case-strip__pills">
          {pending > 0 ? (
            <span className="ws-pill ws-pill--neutral">{displayCount(pending)} {t('case.strip.pendingShort')}</span>
          ) : (
            <span className="ws-strip-muted">{t('case.strip.nonePending')}</span>
          )}
          {conflicts > 0 ? (
            <span className="ws-pill ws-pill--caution">
              <Icon name="warning" className="ws-pill__icon" />
              {conflicts === 1
                ? t('case.strip.conflictOne')
                : t('case.strip.conflictShort', { count: conflicts })}
            </span>
          ) : null}
        </div>
      </Link>
    </div>
  )
}