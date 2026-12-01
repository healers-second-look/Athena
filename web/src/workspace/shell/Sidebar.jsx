import { NavLink } from 'react-router-dom'
import { Icon } from '../components/Icon.jsx'
import { IconButton } from '../components/IconButton.jsx'
import { Tooltip } from '../components/Tooltip.jsx'
import { t } from '../i18n/index.js'

const NAV = [
  { to: '/w', icon: 'groups', labelKey: 'nav.patients' },
  { to: '/w/ui', icon: 'palette', labelKey: 'nav.uiGallery', devOnly: true },
]

function NavItem({ item, collapsed }) {
  const label = t(item.labelKey)
  const link = (
    <NavLink
      to={item.to}
      className={({ isActive }) => `ws-nav-item ${isActive ? 'ws-nav-item--active' : ''}`}
      end={item.to === '/w'}
    >
      <Icon name={item.icon} className="ws-nav-item__icon" />
      {!collapsed ? <span className="ws-nav-item__label">{label}</span> : null}
    </NavLink>
  )
  if (collapsed) {
    return <Tooltip label={label}>{link}</Tooltip>
  }
  return link
}

export function Sidebar({ collapsed, onToggleCollapse }) {
  return (
    <aside className={`ws-sidebar ${collapsed ? 'ws-sidebar--collapsed' : ''}`}>
      <div className="ws-sidebar__brand">
        <Icon name="neurology" className="ws-sidebar__mark" />
        {!collapsed ? <span className="ws-sidebar__title">{t('app.name')}</span> : null}
      </div>
      <nav className="ws-sidebar__nav" aria-label={t('nav.workspace')}>
        {NAV.filter((item) => !item.devOnly || import.meta.env.DEV).map((item) => (
          <NavItem key={item.to} item={item} collapsed={collapsed} />
        ))}
      </nav>
      <div className="ws-sidebar__footer">
        <IconButton
          icon={collapsed ? 'chevron_right' : 'chevron_left'}
          label={t('nav.sidebarToggle')}
          onClick={onToggleCollapse}
        />
      </div>
    </aside>
  )
}