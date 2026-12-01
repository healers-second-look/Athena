import { ComponentGallery } from './ComponentGallery.jsx'
import { IconButton } from '../components/IconButton.jsx'
import { t } from '../i18n/index.js'
import { useTheme } from '../theme/ThemeProvider.jsx'

export function GalleryDevPreview() {
  const { theme, setTheme, themes } = useTheme()
  return (
    <div className="ws-root ws-gallery-preview">
      <header className="ws-gallery-preview__bar">
        <h1 className="ws-page-title">{t('gallery.title')}</h1>
        <div className="ws-gallery-preview__themes" role="group" aria-label={t('theme.select')}>
          {themes.map((th) => (
            <button
              key={th}
              type="button"
              className={`ws-theme-pill ${theme === th ? 'ws-theme-pill--active' : ''}`}
              onClick={() => setTheme(th)}
            >
              {t(`theme.${th === 'high-contrast' ? 'highContrast' : th}`)}
            </button>
          ))}
        </div>
      </header>
      <ComponentGallery embedded />
    </div>
  )
}