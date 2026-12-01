import { useState } from 'react'
import { Alert } from '../components/Alert.jsx'
import { Badge, CountBadge } from '../components/Badge.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { FilterChips } from '../components/Chip.jsx'
import { EmptyState } from '../components/EmptyState.jsx'
import { FloatingActionButton } from '../components/FloatingActionButton.jsx'
import { Icon } from '../components/Icon.jsx'
import { Panel } from '../components/Panel.jsx'
import { ProgressStrip } from '../components/ProgressStrip.jsx'
import { Skeleton } from '../components/Skeleton.jsx'
import { Spinner } from '../components/Spinner.jsx'
import { StatusBadge } from '../components/StatusBadge.jsx'
import { StickyActionBar } from '../components/StickyActionBar.jsx'
import { Tabs } from '../components/Tabs.jsx'
import { Tooltip } from '../components/Tooltip.jsx'
import { useToast } from '../components/Toast.jsx'
import { ALERT_LEVELS } from '../lib/alertMeta.js'
import { t } from '../i18n/index.js'
import { useReducedMotion } from '../hooks/useReducedMotion.js'

function GallerySection({ title, children }) {
  return (
    <Card className="ws-gallery__section">
      <h2 className="ws-section-title">{title}</h2>
      <div className="ws-gallery__section-body">{children}</div>
    </Card>
  )
}

export function ComponentGallery({ embedded = false }) {
  const { toast, undoable } = useToast()
  const reduced = useReducedMotion()
  const [filters, setFilters] = useState('a')
  const [panelOpen, setPanelOpen] = useState(false)
  const [count, setCount] = useState(3)
  const [sticky, setSticky] = useState(true)

  return (
    <div className={`ws-gallery ${embedded ? 'ws-gallery--embedded' : ''}`}>
      {!embedded ? (
        <header className="ws-gallery__hero">
          <h1 className="ws-page-title">{t('gallery.title')}</h1>
          <p className="ws-muted">
            {t('gallery.reducedMotion')}: {reduced ? t('gallery.reducedOn') : t('gallery.reducedOff')}
          </p>
        </header>
      ) : null}
      <div className="ws-gallery__grid">
        <GallerySection title={t('gallery.alertsSection')}>
          <div className="ws-stack">
            {ALERT_LEVELS.map((level) => (
              <Alert key={level} level={level} />
            ))}
          </div>
        </GallerySection>
        <GallerySection title={t('gallery.badgesSection')}>
          <div className="ws-stack ws-stack--row">
            {ALERT_LEVELS.map((level) => (
              <StatusBadge key={level} level={level} />
            ))}
          </div>
        </GallerySection>
        <GallerySection title={t('gallery.buttonsSection')}>
          <div className="ws-stack ws-stack--row ws-stack--wrap">
            <Button variant="primary" onClick={() => toast(t('gallery.toastInfoBody'), { level: 'info' })}>
              {t('gallery.infoToast')}
            </Button>
            <Button variant="secondary" onClick={() => toast(t('gallery.toastWarningBody'), { level: 'warning' })}>
              {t('gallery.warningToast')}
            </Button>
            <Button
              variant="ghost"
              onClick={() =>
                undoable(t('gallery.undoToastBody'), () => {}, { level: 'advisory' })
              }
            >
              {t('gallery.undoToast')}
            </Button>
            <Button risk="high" onClick={() => toast(t('dialog.confirmBody'), { level: 'caution' })}>
              {t('gallery.highRisk')}
            </Button>
          </div>
        </GallerySection>
        <GallerySection title={t('gallery.chipsSection')}>
          <FilterChips
            options={[
              { id: 'a', label: t('gallery.chip.alpha'), count: 4 },
              { id: 'b', label: t('gallery.chip.beta'), count: 2 },
            ]}
            value={filters}
            onChange={setFilters}
          />
        </GallerySection>
        <GallerySection title={t('gallery.dataSection')}>
          <div className="ws-stack ws-stack--row">
            <Badge>{t('gallery.badgeNew')}</Badge>
            <CountBadge value={count} />
            <Button variant="ghost" onClick={() => setCount((c) => c + 1)} aria-label={t('gallery.increment')}>
              +
            </Button>
          </div>
          <ProgressStrip done={6} total={9} />
          <Skeleton style={{ height: 48, marginTop: 12 }} />
        </GallerySection>
        <GallerySection title={t('gallery.patternsSection')}>
          <Card onClick={() => setPanelOpen(true)}>{t('gallery.motionDemo')}</Card>
          <Tabs
            tabs={[
              { id: 'one', label: t('gallery.tabOne'), content: <EmptyState /> },
              { id: 'two', label: t('gallery.tabTwo'), content: <p className="ws-muted">{t('tier2.signalNote')}</p> },
            ]}
          />
          <Tooltip label={t('alert.info')}>
            <Button variant="ghost" aria-label={t('alert.info')}>
              ?
            </Button>
          </Tooltip>
          <Spinner />
        </GallerySection>
      </div>
      <FloatingActionButton onClick={() => setSticky((v) => !v)} label={t('gallery.fabLabel')}>
        <Icon name="add" />
      </FloatingActionButton>
      <StickyActionBar count={2} visible={sticky} onAction={() => setSticky(false)} />
      <Panel open={panelOpen} onClose={() => setPanelOpen(false)} title={t('gallery.title')}>
        <p className="ws-muted">{t('gallery.motionDemo')}</p>
      </Panel>
    </div>
  )
}