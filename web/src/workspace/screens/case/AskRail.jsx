import { useEffect, useRef } from 'react'
import { AskPanel } from '../../ask/AskPanel.jsx'
import { useAskContext } from '../../ask/AskContext.jsx'
import { Icon } from '../../components/Icon.jsx'
import { Tooltip } from '../../components/Tooltip.jsx'
import { useMediaQuery } from '../../hooks/useMediaQuery.js'
import { usePersistentState } from '../../hooks/usePersistentState.js'
import { t } from '../../i18n/index.js'

const MIN_W = 320
const MAX_W = 520
const DEFAULT_W = 380

export function AskRail({ children, caseId, summary }) {
  const wide = useMediaQuery('(min-width: 1440px)')
  const { railOpen: open, setRailOpen: setOpen } = useAskContext()
  const [width, setWidth] = usePersistentState('ws-ask-rail-w', DEFAULT_W)
  const dragging = useRef(false)

  useEffect(() => {
    if (!wide) setOpen(false)
  }, [wide, setOpen])

  const railW = open ? Math.min(MAX_W, Math.max(MIN_W, width)) : 48

  useEffect(() => {
    const onMove = (e) => {
      if (!dragging.current) return
      const next = window.innerWidth - e.clientX
      setWidth(Math.min(MAX_W, Math.max(MIN_W, next)))
    }
    const onUp = () => {
      dragging.current = false
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
  }, [setWidth])

  return (
    <div className="ws-case-layout" style={{ '--ask-rail-w': `${railW}px` }}>
      <div className="ws-case-main">
        {children}
      </div>
      <aside className={`ws-ask-rail ${open ? 'ws-ask-rail--open' : 'ws-ask-rail--collapsed'}`}>
        {open ? (
          <>
            <motionCapture
              className="ws-ask-rail__sep"
              role="separator"
              aria-orientation="vertical"
              onPointerDown={() => {
                dragging.current = true
              }}
            />
            <motionCapture className="ws-ask-rail__body">
              <header className="ws-ask-rail__head">
                <span>{t('case.askRailTitle')}</span>
                <button type="button" className="ws-ask-rail__close" onClick={() => setOpen(false)} aria-label={t('button.close')}>
                  <Icon name="close" />
                </button>
              </header>
              {caseId ? <AskPanel caseId={caseId} summary={summary} /> : null}
            </motionCapture>
          </>
        ) : (
          <Tooltip label={t('case.askRailToggle')}>
            <button
              type="button"
              className="ws-ask-rail__toggle"
              onClick={() => setOpen(true)}
              aria-label={t('case.askRailToggle')}
            >
              <Icon name="chat" />
            </button>
          </Tooltip>
        )}
      </aside>
    </div>
  )
}

function motionCapture({ className, children, ...rest }) {
  return (
    <div className={className} {...rest}>
      {children}
    </div>
  )
}