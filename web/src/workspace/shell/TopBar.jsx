import { useEffect, useRef, useState } from 'react'
import { connectionStore } from '../api/http.js'
import { Button } from '../components/Button.jsx'
import { Icon } from '../components/Icon.jsx'
import { IconButton } from '../components/IconButton.jsx'
import { t } from '../i18n/index.js'
import { useTheme } from '../theme/ThemeProvider.jsx'

const TITLES = new Set(['dr', 'dr.', 'prof', 'prof.', 'mr', 'mr.', 'mrs', 'mrs.', 'ms', 'ms.'])

export function initials(name = '') {
  // Use only words that start with a letter (drops "(synthetic)", "-"), and
  // skip titles such as "Dr" so "Dr Asha Rao" gives "AR", not "DR".
  const words = name
    .replace(/\([^)]*\)/g, ' ')
    .trim()
    .split(/\s+/)
    .filter((w) => /^\p{L}/u.test(w))
  const parts = words.filter((w) => !TITLES.has(w.toLowerCase()))
  const use = parts.length ? parts : words
  if (!use.length) return '?'
  if (use.length === 1) return use[0].slice(0, 2).toUpperCase()
  return (use[0][0] + use[use.length - 1][0]).toUpperCase()
}

export function TopBar({ onOpenSearch, onToggleSidebar, staff, onSignOut, compact }) {
  const [conn, setConn] = useState(connectionStore)
  const { theme, setTheme, themes } = useTheme()
  const [themeOpen, setThemeOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const themeRef = useRef(null)
  const menuRef = useRef(null)

  useEffect(() => connectionStore.subscribe(setConn), [])

  useEffect(() => {
    const close = (e) => {
      if (themeRef.current && !themeRef.current.contains(e.target)) setThemeOpen(false)
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false)
    }
    document.addEventListener('click', close)
    return () => document.removeEventListener('click', close)
  }, [])

  const online = conn.online && conn.serverReachable

  return (
    <header className="ws-topbar">
      <IconButton
        icon={compact ? 'menu' : 'side_navigation'}
        label={compact ? t('nav.patients') : t('nav.sidebarToggle')}
        onClick={onToggleSidebar}
      />
      <button type="button" className="ws-search-trigger" onClick={onOpenSearch}>
        <Icon name="search" />
        <span className="ws-search-trigger__text">{t('shell.search.placeholder')}</span>
        <kbd className="ws-kbd">⌘K</kbd>
      </button>
      <div className="ws-topbar__spacer" />
      <div className="ws-status-cluster" role="status">
        <span className={`ws-status-dot ${online ? 'ws-status-dot--ok' : 'ws-status-dot--warn'}`} aria-hidden />
        <span className="ws-status-text">
          {online ? t('shell.status.connected') : t('shell.status.offline')}
        </span>
      </div>
      <div className="ws-menu-anchor" ref={themeRef}>
        <IconButton
          icon="contrast"
          label={t('theme.select')}
          onClick={(e) => {
            e.stopPropagation()
            setThemeOpen((v) => !v)
          }}
        />
        {themeOpen ? (
          <ul className="ws-popover-menu" role="menu">
            {themes.map((th) => (
              <li key={th} role="none">
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked={theme === th}
                  className={theme === th ? 'is-active' : ''}
                  onClick={() => {
                    setTheme(th)
                    setThemeOpen(false)
                  }}
                >
                  {t(`theme.${th === 'high-contrast' ? 'highContrast' : th}`)}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="ws-menu-anchor" ref={menuRef}>
        <button
          type="button"
          className="ws-avatar-btn"
          aria-label={staff?.display_name || t('auth.menu.account')}
          onClick={(e) => {
            e.stopPropagation()
            setMenuOpen((v) => !v)
          }}
        >
          <span className="ws-avatar-btn__initials">{initials(staff?.display_name)}</span>
        </button>
        {menuOpen ? (
          <div className="ws-popover-menu ws-popover-menu--wide">
            <p className="ws-popover-menu__title">{staff?.display_name}</p>
            <Button variant="ghost" size="sm" onClick={onSignOut} className="ws-btn--block">
              {t('auth.menu.signOut')}
            </Button>
          </div>
        ) : null}
      </div>
    </header>
  )
}