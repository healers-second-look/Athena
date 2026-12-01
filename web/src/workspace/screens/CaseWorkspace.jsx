import { useEffect } from 'react'
import { NavLink, Navigate, Route, Routes, useParams } from 'react-router-dom'
import { registerCommand, unregisterCommand } from '../components/CommandPalette.jsx'
import { Skeleton } from '../components/Skeleton.jsx'
import { Alert } from '../components/Alert.jsx'
import { useMediaQuery } from '../hooks/useMediaQuery.js'
import { t } from '../i18n/index.js'
import { useCase, useChanges, useProposalCounts, useTimeline } from '../data/useResource.js'
import { AskRail } from './case/AskRail.jsx'
import { CaseStrip } from './case/CaseStrip.jsx'
import { OverviewTab } from './case/OverviewTab.jsx'
import { TimelineTab } from './case/TimelineTab.jsx'
import { PlaceholderTab } from './case/PlaceholderTab.jsx'
import { ReviewTab } from './case/review/ReviewTab.jsx'
import { CaseUploadProvider } from './case/CaseUploadContext.jsx'

const TABS = [
  { id: 'overview', labelKey: 'case.tabs.overview' },
  { id: 'review', labelKey: 'case.tabs.review', countKey: 'pending' },
  { id: 'timeline', labelKey: 'case.tabs.timeline' },
  { id: 'trials', labelKey: 'case.tabs.trials' },
  { id: 'ask', labelKey: 'case.tabs.ask' },
]

export function CaseWorkspace() {
  const { caseId } = useParams()
  const compact = useMediaQuery('(max-width: 900px)')
  const { data: summary, loading, error, alertLevel, revalidate } = useCase(caseId)
  const { data: changes, revalidate: refreshChanges } = useChanges(caseId)
  const { data: timelineBundle, loading: timelineLoading } = useTimeline(caseId)
  const { data: proposalCounts } = useProposalCounts(caseId)

  useEffect(() => {
    for (const tab of TABS) {
      registerCommand(`case-${caseId}-${tab.id}`, {
        id: `case-${caseId}-${tab.id}`,
        title: t('command.goTab', { tab: t(tab.labelKey) }),
        keywords: tab.id,
        run: () => {
          window.location.href = `/w/cases/${caseId}/${tab.id}`
        },
      })
    }
    return () => {
      for (const tab of TABS) {
        unregisterCommand(`case-${caseId}-${tab.id}`)
      }
    }
  }, [caseId])

  const frame = (
    <div className="ws-case-frame">
      <SelectiveSticky>
        {loading ? <Skeleton className="ws-case-strip-skeleton" /> : null}
        {error ? <Alert level={alertLevel || 'caution'}>{error.message}</Alert> : null}
        {summary ? (
          <CaseStrip
            caseId={caseId}
            summary={summary}
            counts={{
              pending: proposalCounts?.pending,
              conflicts: proposalCounts?.conflicts || 0,
            }}
          />
        ) : null}
        <nav className={`ws-case-tabs ${compact ? 'ws-case-tabs--scroll' : ''}`} aria-label={t('case.tabs.region')}>
          {TABS.map((tab) => (
            <NavLink
              key={tab.id}
              to={tab.id}
              className={({ isActive }) => `ws-case-tabs__tab ${isActive ? 'ws-case-tabs__tab--active' : ''}`}
              end={tab.id === 'overview'}
            >
              {t(tab.labelKey)}
              {tab.countKey && (proposalCounts?.pending || 0) > 0 ? (
                <span className="ws-case-tabs__count">{proposalCounts.pending}</span>
              ) : null}
            </NavLink>
          ))}
        </nav>
      </SelectiveSticky>
      <FlowBody />
    </div>
  )

  function FlowBody() {
    return (
      <Routes>
        <Route index element={<Navigate to="overview" replace />} />
        <Route
          path="overview"
          element={
            summary ? (
              <OverviewTab
                caseId={caseId}
                summary={summary}
                changes={changes}
                onSeen={() => {
                  refreshChanges({ force: true })
                  revalidate({ force: true })
                }}
              />
            ) : (
              <Skeleton className="ws-overview-skeleton" />
            )
          }
        />
        <Route path="review" element={<ReviewTab caseId={caseId} />} />
        <Route path="timeline" element={<TimelineTab bundle={timelineBundle} loading={timelineLoading} />} />
        <Route path="trials" element={<PlaceholderTab />} />
        <Route path="ask" element={<PlaceholderTab />} />
      </Routes>
    )
  }

  const refreshIntake = () => {
    revalidate({ force: true })
    window.dispatchEvent(new CustomEvent('ws-case-intake-refresh', { detail: { caseId } }))
  }

  const wrapped = (
    <CaseUploadProvider caseId={caseId} onRefresh={refreshIntake}>
      {frame}
    </CaseUploadProvider>
  )

  if (compact) {
    return <div className="ws-case-workspace ws-case-workspace--phone">{wrapped}</div>
  }

  return (
    <div className="ws-case-workspace">
      <AskRail>{wrapped}</AskRail>
    </div>
  )
}

function SelectiveSticky({ children }) {
  return <motionDiv className="ws-case-sticky">{children}</motionDiv>
}

function motionDiv({ className, children }) {
  return <div className={className}>{children}</div>
}