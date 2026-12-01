import './styles/components.css'
import { Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthProvider.jsx'
import { RequireAuth } from './auth/RequireAuth.jsx'
import { ToastProvider } from './components/Toast.jsx'
import { ComponentGallery } from './routes/ComponentGallery.jsx'
import { PatientsScreen } from './screens/PatientsScreen.jsx'
import { CaseWorkspace } from './screens/CaseWorkspace.jsx'
import { SignInScreen } from './screens/SignInScreen.jsx'
import { SessionExpiredScreen, SignedOutScreen } from './screens/SessionScreens.jsx'
import { WorkspaceShell } from './shell/WorkspaceShell.jsx'
import { ThemeProvider } from './theme/ThemeProvider.jsx'

export default function WorkspaceApp() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <Routes>
            <Route path="sign-in" element={<SignInScreen />} />
            <Route path="session-expired" element={<SessionExpiredScreen />} />
            <Route path="signed-out" element={<SignedOutScreen />} />
            <Route
              element={
                <RequireAuth>
                  <WorkspaceShell />
                </RequireAuth>
              }
            >
              <Route index element={<PatientsScreen />} />
              <Route path="patients" element={<PatientsScreen />} />
              <Route path="cases/:caseId/*" element={<CaseWorkspace />} />
              {import.meta.env.DEV ? <Route path="ui" element={<ComponentGallery />} /> : null}
            </Route>
          </Routes>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  )
}