import { useEffect, useRef } from 'react'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { Icon } from '../components/Icon.jsx'
import { t } from '../i18n/index.js'
import { useReducedMotion } from '../hooks/useReducedMotion.js'

function formatRecording(s) {
  const m = Math.floor(s / 60)
  const sec = String(s % 60).padStart(2, '0')
  return `${m}:${sec}`
}

export function CorrectionBar({
  typedText,
  onTypedChange,
  onTypedSubmit,
  onMicDown,
  onMicUp,
  onMicToggle,
  recording,
  recordingSeconds,
  level,
  showCountdown,
  remainingS,
  micPressed,
  alertKey,
  alertLevel = 'caution',
  onRetry,
  retryVisible,
  liveMessage,
  inputRef,
}) {
  const reduced = useReducedMotion()
  const ringRef = useRef(null)

  useEffect(() => {
    if (reduced || !ringRef.current) return
    const scale = 1 + Math.min(0.35, level * 0.5)
    ringRef.current.style.transform = `scale(${scale})`
  }, [level, reduced])

  return (
    <div className="ws-correction-bar" data-recording={recording ? 'true' : 'false'}>
      <div className="ws-sr-live" aria-live="polite">
        {liveMessage}
      </div>
      {alertKey ? <Alert level={alertLevel}>{t(alertKey)}</Alert> : null}
      {retryVisible ? (
        <Button variant="secondary" onClick={onRetry}>
          {t('correction.retry')}
        </Button>
      ) : null}
      <div className="ws-correction-bar__row">
        <input
          ref={inputRef}
          type="text"
          className="ws-correction-input"
          placeholder={t('correction.placeholder')}
          value={typedText}
          onChange={(e) => onTypedChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              onTypedSubmit()
            }
          }}
          aria-label={t('correction.placeholder')}
        />
        <div className="ws-correction-mic-wrap">
          {recording && showCountdown ? (
            <span className="ws-correction-countdown" aria-hidden="true">
              {remainingS}
            </span>
          ) : null}
          <div
            className={`ws-correction-mic-ring ${reduced ? 'ws-correction-mic-ring--static' : ''}`}
            ref={ringRef}
          >
            <button
              type="button"
              className="ws-correction-mic"
              aria-pressed={micPressed}
              aria-label={
                recording
                  ? t('correction.mic.recording', { time: formatRecording(recordingSeconds) })
                  : t('correction.mic.hold')
              }
              onPointerDown={(e) => {
                e.preventDefault()
                onMicDown()
              }}
              onPointerUp={onMicUp}
              onPointerLeave={onMicUp}
              onClick={onMicToggle}
            >
              <Icon name="mic" />
            </button>
          </div>
          {recording ? (
            <span className="ws-correction-rec-label">
              {t('correction.mic.recording', { time: formatRecording(recordingSeconds) })}
            </span>
          ) : null}
        </div>
        <Button variant="primary" onClick={onTypedSubmit} disabled={!typedText?.trim()}>
          {t('correction.send')}
        </Button>
      </div>
    </div>
  )
}