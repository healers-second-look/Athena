import { useMemo, useState } from 'react'
import { FloatingActionButton } from '../../components/FloatingActionButton.jsx'
import { Icon } from '../../components/Icon.jsx'
import { CorrectionFlow, useCorrectionExpand } from '../../correction/CorrectionFlow.jsx'
import { markCaseSeen, useDocuments, useProposals } from '../../data/useResource.js'
import { Card } from '../../components/Card.jsx'
import { Button } from '../../components/Button.jsx'
import { Alert } from '../../components/Alert.jsx'
import { t } from '../../i18n/index.js'
import { useCaseUpload } from './CaseUploadContext.jsx'
import { CaseDocumentsContext, ProvenanceDrawer, SourceChip } from './ProvenanceDrawer.jsx'
import { IconButton } from '../../components/IconButton.jsx'
import { useAskContext } from '../../ask/AskContext.jsx'
import { factQuestion } from '../../ask/askPrefill.js'

function FactRow({ label, value, fact, onProvenance, onAsk }) {
  return (
    <dl className="ws-dl-row">
      <dt>{label}</dt>
      <dd className="ws-dl-row__value">{value}</dd>
      <dd className="ws-dl-row__source">
        <SourceChip source={fact?.source} occurredAt={fact?.occurred_at} onOpen={() => onProvenance(fact)} />
        {onAsk ? (
          <IconButton
            className="ws-ask-about"
            icon="chat"
            label={t('ask.aboutThis')}
            onClick={() => onAsk(fact, label)}
          />
        ) : null}
      </dd>
    </dl>
  )
}

function groupChanges(changes) {
  const groups = new Map()
  for (const c of changes || []) {
    const key = c.at ? new Date(c.at).toLocaleDateString(undefined, { dateStyle: 'medium' }) : t('overview.unknownDay')
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(c)
  }
  return [...groups.entries()]
}

export function OverviewTab({ caseId, summary, changes, onSeen }) {
  const { openAsk, setRailOpen } = useAskContext()
  const { openUpload } = useCaseUpload()
  const askFromFact = (fact, label) => {
    const gene = fact?.gene || label
    const variant = fact?.variant || (typeof fact?.value === 'string' ? fact.value : '')
    openAsk({
      question: factQuestion({ gene, variant, cancerType: summary?.cancer_type }),
      mode: 'rail',
    })
    setRailOpen(true)
  }
  const { data: proposals, revalidate: refreshProposals } = useProposals(caseId)
  const { data: documents } = useDocuments(caseId)
  const docsById = useMemo(
    () => Object.fromEntries((documents || []).map((d) => [d.id, d])),
    [documents],
  )
  const correction = useCorrectionExpand()
  const pending = useMemo(
    () => (proposals || []).filter((p) => p.status === 'pending' || p.status === 'edited'),
    [proposals],
  )
  const [provFact, setProvFact] = useState(null)
  const cs = summary?.current_state || {}
  const unseen = (changes?.changes || []).length > 0
  const grouped = useMemo(() => groupChanges(changes?.changes), [changes])

  const abnormalLabs = (cs.labs || []).filter((l) => l.flag && l.flag.toLowerCase() !== 'normal')
  const normalLabs = (cs.labs || []).filter((l) => !l.flag || l.flag.toLowerCase() === 'normal')
  const [showAllLabs, setShowAllLabs] = useState(false)

  return (
    <CaseDocumentsContext.Provider value={docsById}>
      <div className="ws-overview">
        <div className="ws-overview__upload">
          <Button variant="primary" onClick={openUpload}>
            {t('review.upload.open')}
          </Button>
        </div>
        {unseen ? (
          <Card className="ws-overview__changes">
            <h2 className="ws-serif">{t('overview.whatChanged')}</h2>
            {grouped.map(([day, rows]) => (
              <section key={day} className="ws-change-day">
                <h3 className="ws-change-day__title">{day}</h3>
                <ul className="ws-change-list">
                  {rows.map((c) => (
                    <li key={c.triggering_event_id}>
                      <Icon name="change_circle" className="ws-change-list__icon" />
                      <div>
                        <span className="ws-change-list__summary">{c.summary}</span>
                        {c.at ? (
                          <time className="ws-muted ws-change-list__time" dateTime={c.at}>
                            {new Date(c.at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}
                          </time>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
            <Button
              variant="secondary"
              onClick={async () => {
                await markCaseSeen(caseId)
                onSeen?.()
              }}
            >
              {t('overview.markSeen')}
            </Button>
          </Card>
        ) : null}

        <div className="ws-overview__grid">
          <Card>
            <h3 className="ws-serif">{t('overview.diagnosisSection')}</h3>
            <FactRow label={t('overview.cancerType')} value={summary?.cancer_type} onProvenance={setProvFact} />
            <FactRow label={t('overview.primarySite')} value={summary?.primary_site || t('case.strip.notRecorded')} onProvenance={setProvFact} />
            <FactRow label={t('overview.histology')} value={summary?.histology || t('case.strip.notRecorded')} onProvenance={setProvFact} />
            <FactRow label={t('overview.stage')} value={summary?.stage || t('case.strip.notRecorded')} onProvenance={setProvFact} />
            <FactRow label={t('overview.age')} value={summary?.age_years != null ? String(summary.age_years) : t('case.strip.notRecorded')} onProvenance={setProvFact} />
          </Card>

          <Card>
            <h3 className="ws-serif">{t('overview.molecular')}</h3>
            {(cs.alterations || []).map((a) => (
              <FactRow
                key={`${a.gene}-${a.variant}`}
                label={a.gene}
                value={`${a.variant}${a.vaf != null ? ` · VAF ${Math.round(a.vaf * 100)}%` : ''}`}
                fact={a}
                onProvenance={setProvFact}
                onAsk={askFromFact}
              />
            ))}
            {(cs.biomarkers || []).map((b) => (
              <FactRow
                key={b.name}
                label={b.name}
                value={`${b.value}${b.unit ? ` ${b.unit}` : ''}`}
                fact={b}
                onProvenance={setProvFact}
                onAsk={askFromFact}
              />
            ))}
          </Card>

          <Card>
            <h3 className="ws-serif">{t('overview.treatment')}</h3>
            {(cs.treatments || []).map((tr, i) => (
              <FactRow
                key={`${tr.regimen}-${i}`}
                label={tr.line != null ? t('overview.line', { n: tr.line }) : t('overview.lineUnknown')}
                value={`${tr.regimen} · ${tr.action}`}
                fact={tr}
                onProvenance={setProvFact}
                onAsk={askFromFact}
              />
            ))}
          </Card>

          <Card>
            <h3 className="ws-serif">{t('overview.performanceLabs')}</h3>
            {cs.performance_status ? (
              <FactRow
                label={cs.performance_status.scale}
                value={String(cs.performance_status.value)}
                fact={cs.performance_status}
                onProvenance={setProvFact}
              />
            ) : (
              <p className="ws-muted">{t('case.strip.notRecorded')}</p>
            )}
            {abnormalLabs.map((lab) => (
              <div key={lab.analyte} className="ws-lab-flag">
                <Alert level="caution">{`${lab.analyte}: ${lab.value}${lab.unit ? ` ${lab.unit}` : ''}`}</Alert>
                <SourceChip source={lab.source} occurredAt={lab.occurred_at} onOpen={() => setProvFact(lab)} />
              </div>
            ))}
            {normalLabs.length > 0 ? (
              <Button variant="ghost" onClick={() => setShowAllLabs((v) => !v)}>
                {showAllLabs ? t('overview.hideLabs') : t('overview.showAllLabs')}
              </Button>
            ) : null}
            {showAllLabs
              ? normalLabs.map((lab) => (
                  <FactRow
                    key={lab.analyte}
                    label={lab.analyte}
                    value={`${lab.value}${lab.unit ? ` ${lab.unit}` : ''}`}
                    fact={lab}
                    onProvenance={setProvFact}
                  />
                ))
              : null}
          </Card>

          <Card>
            <h3 className="ws-serif">{t('overview.comorbidities')}</h3>
            {(cs.comorbidities || []).length === 0 ? (
              <p className="ws-muted">{t('case.strip.notRecorded')}</p>
            ) : (
              cs.comorbidities.map((c) => (
                <FactRow
                  key={c.condition}
                  label={c.condition}
                  value={c.status || t('case.strip.notRecorded')}
                  fact={c}
                  onProvenance={setProvFact}
                />
              ))
            )}
          </Card>

          <Card>
            <h3 className="ws-serif">{t('overview.openQuestions')}</h3>
            {(summary?.open_questions || []).length === 0 ? (
              <p className="ws-muted">{t('case.strip.notRecorded')}</p>
            ) : (
              <ul>
                {summary.open_questions.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <ProvenanceDrawer open={Boolean(provFact)} onClose={() => setProvFact(null)} fact={provFact} />
        <FloatingActionButton
          label={t('correction.fab')}
          onClick={() => correction.setOpen(true)}
          className="ws-overview-fab"
        >
          <Icon name="mic" />
        </FloatingActionButton>
        <CorrectionFlow
          caseId={caseId}
          filteredProposals={pending}
          selectedId={pending[0]?.id}
          proposals={proposals || []}
          expanded={correction.open}
          onApplied={() => refreshProposals({ force: true })}
        />
      </div>
    </CaseDocumentsContext.Provider>
  )
}
