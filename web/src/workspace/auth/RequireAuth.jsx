import { Navigate, useLocation } from 'react-router-dom'
import { Skeleton } from '../components/Skeleton.jsx'
import { GalleryDevPreview } from '../routes/GalleryDevPreview.jsx'
import { useAuth } from './AuthProvider.jsx'
import { sanitizeNextPath } from './authPaths.js'

export function RequireAuth({ children }) {
  const { staff, loading } = useAuth()
  const location = useLocation()

  const devPreview =
    import.meta.env.DEV &&
    location.pathname.replace(/\/$/, '').endsWith('/w/ui') &&
    new URLSearchParams(location.search).get('preview') === '1'

  if (devPreview) {
    return <GalleryDevPreview />
  }

  if (loading) {
    return (
      <div className="ws-auth" aria-busy="true">
        <Skeleton style={{ width: 320, height: 120 }} />
      </div>
    )
  }

  if (!staff) {
    const next = sanitizeNextPath(location.pathname)
    return <Navigate to={`/w/sign-in?next=${encodeURIComponent(next)}`} replace />
  }

  return children
}