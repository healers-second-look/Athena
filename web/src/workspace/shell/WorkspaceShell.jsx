import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider.jsx'
import { CommandPalette, registerCommand, unregisterCommand, useCommandPaletteToggle } from '../components/CommandPalette.jsx'
import { Button } from '../components/Button.jsx'
import { Panel } from '../components/Panel.jsx'
import { useMediaQuery } from '../hooks/useMediaQuery.js'
import { usePersistentState } from '../hooks/usePersistentState.js'
import { useShortcuts } from '../hooks/useShortcuts.js'
import { t } from '../i18n/index.js'
import { Sidebar } from './Sidebar.jsx'
import { TopBar } from './TopBar.jsx'
import { useEffect } from 'react'

export function WorkspaceShell() {
  const compact = useMediaQuery('(max-width: 900px)')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [collapsed, setCollapsed] = usePersistentState('ws-sidebar-collapsed', false)
  const { staff, signOut } = useAuth()
  const [paletteOpen, setPaletteOpen] = useCommandPaletteToggle()
  const { helpOpen, setHelpOpen, listShortcuts } = useShortcuts()

  useEffect(() => {
    registerCommand('nav-patients', {
      id: 'nav-patients',
      title: t('nav.patients'),
      run: () => {
        window.location.href = '/w'
      },
    })
    registerCommand('nav-gallery', {
      id: 'nav-gallery',
      title: t('nav.uiGallery'),
      run: () => {
        window.location.href = '/w/ui'
      },
    })
    registerCommand('go-patient', {
      id: 'go-patient',
      title: t('command.goPatientHint'),
      keywords: 'patient search',
      run: () => setPaletteOpen(true),
    })
    return () => unregisterCommand('go-patient')
  }, [setPaletteOpen])

  const sidebarW = collapsed && !compact ? '64px' : 'var(--sidebar-width)'

  return (
    <div
      className={`ws-root ws-shell ${compact ? 'ws-shell--compact' : ''} ${collapsed ? 'ws-shell--collapsed' : ''}`}
      style={{ '--sidebar-w': sidebarW }}
    >
      {!compact ? <Sidebar collapsed={collapsed} onToggleCollapse={() => setCollapsed((v) => !v)} /> : null}
      <TopBar
        compact={compact}
        staff={staff}
        onSignOut={signOut}
        onOpenSearch={() => setPaletteOpen(true)}
        onToggleSidebar={() => (compact ? setSidebarOpen(true) : setCollapsed((v) => !v))}
      />
      <main className="ws-main">
        <Outlet />
      </main>
      {compact ? (
        <Panel open={sidebarOpen} onClose={() => setSidebarOpen(false)} title={t('app.name')}>
          <Sidebar collapsed={false} onToggleCollapse={() => setSidebarOpen(false)} />
        </Panel>
      ) : null}
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      {helpOpen ? (
        <div className="ws-shortcuts-overlay" onClick={() => setHelpOpen(false)}>
          <div className="ws-shortcuts-panel" onClick={(e) => e.stopPropagation()}>
            <h2>{t('shortcuts.title')}</h2>
            <ul>
              {listShortcuts().map((s) => (
                <li key={s.id || s.title}>{s.title || s.id}</li>
              ))}
            </ul>
            <Button variant="ghost" onClick={() => setHelpOpen(false)}>
              {t('shortcuts.close')}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  )
}