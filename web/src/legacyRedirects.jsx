// Old case screens retired in favour of the doctor workspace (/w/*).
import { Navigate, useParams } from 'react-router-dom'

export function LegacyCaseRedirect() {
  const { id } = useParams()
  return <Navigate to={`/w/cases/${id}`} replace />
}

export function LegacyQueueRedirect() {
  const { id } = useParams()
  return <Navigate to={`/w/cases/${id}/review`} replace />
}

export function LegacyTimelineRedirect() {
  const { id } = useParams()
  return <Navigate to={`/w/cases/${id}/timeline`} replace />
}

export function LegacyFindingRedirect() {
  return <Navigate to="/w/" replace />
}
