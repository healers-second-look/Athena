import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import CaseDashboard from './routes/CaseDashboard.jsx'
import ResearchQueue from './routes/ResearchQueue.jsx'
import FindingDetail from './routes/FindingDetail.jsx'
import PatientTimeline from './routes/PatientTimeline.jsx'
import StudyRunner from './routes/StudyRunner.jsx'
import ChatLanding from './routes/ChatLanding.jsx'
import ChatInterface from './routes/ChatInterface.jsx'
import { DEMO_CASE_ID, isFixtureBacked } from './api/client.js'
import { lazy, Suspense, useEffect } from 'react'
const WorkspaceApp = lazy(() => import('./workspace/WorkspaceApp.jsx'))

export default function App() {
  const location = useLocation()
  const isChat = location.pathname.startsWith('/chat')
  const isStudy = location.pathname.startsWith('/study')
  const isWorkspace = location.pathname.startsWith('/w')

  // Toggle body class for chat-specific styles
  useEffect(() => {
    document.body.classList.toggle('chat-surface', isChat)
  }, [isChat])

  return (
    <div className={isChat || isStudy || isWorkspace ? '' : 'wrap'}>
      {!isChat && !isStudy && !isWorkspace && isFixtureBacked() ? (
        <p className="nojs-note">
          Fixture-backed: Subsystem L (the REST API, issue #13) is not wired in.
          Set <code>VITE_API_BASE</code> to point these screens at a live API.
        </p>
      ) : null}
      <Routes>
        <Route path="/" element={<Navigate to="/chat" replace />} />
        <Route path="/cases/:id" element={<CaseDashboard />} />
        <Route path="/cases/:id/queue" element={<ResearchQueue />} />
        <Route path="/cases/:id/timeline" element={<PatientTimeline />} />
        <Route path="/findings/:id" element={<FindingDetail />} />
        {/* Chat surface (issue #103) */}
        <Route path="/chat" element={<ChatLanding />} />
        <Route path="/chat/:id" element={<ChatInterface />} />
        {/* Diff-first evaluation study (issue #136) -- needs ATHENA_STUDY_ENABLED on the API */}
        <Route path="/study/:reviewerIndex" element={<StudyRunner />} />
        <Route
          path="/w/*"
          element={
            <Suspense fallback={<div className="wrap" aria-busy="true" style={{ padding: 24 }} />}>
              <WorkspaceApp />
            </Suspense>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </div>
  )
}

function NotFound() {
  return (
    <>
      <h1>Not found</h1>
      <p className="muted">
        Client routes are <code>/cases/:id</code>, <code>/cases/:id/queue</code>,{' '}
        <code>/cases/:id/timeline</code>, <code>/findings/:id</code>, <code>/chat</code>, and{' '}
        <code>/study/:reviewerIndex</code>.
      </p>
    </>
  )
}
