import { useEffect, useRef } from 'react'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'
import { ASK_QUESTION_MAX } from './askUtils.js'

export function AskComposer({
  value,
  onChange,
  onSend,
  onCancel,
  pending,
  suggestions = [],
  onSuggestion,
  label,
  placeholder,
}) {
  const ref = useRef(null)
  const remain = ASK_QUESTION_MAX - (value?.length || 0)
  const over = remain < 0

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const fn = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault()
        if (!pending && value?.trim() && !over) onSend?.()
      }
    }
    el.addEventListener('keydown', fn)
    return () => el.removeEventListener('keydown', fn)
  }, [onSend, pending, value, over])

  return (
    <div className="ws-ask-composer">
      {suggestions.length ? (
        <div className="ws-ask-suggest">
          {suggestions.map((q) => (
            <button key={q} type="button" className="ws-chip ws-chip--suggest" onClick={() => onSuggestion?.(q)}>
              {q}
            </button>
          ))}
        </div>
      ) : null}
      <label className="ws-ask-composer__label" htmlFor="ws-ask-input">
        {label || t('ask.composer.label')}
      </label>
      <textarea
        id="ws-ask-input"
        ref={ref}
        className="ws-ask-composer__input"
        rows={3}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={pending}
        maxLength={ASK_QUESTION_MAX + 50}
        placeholder={placeholder || t('ask.composer.placeholder')}
      />
      <div className="ws-ask-composer__row">
        <span className={`ws-ask-composer__count ${over ? 'ws-ask-composer__count--over' : ''}`} aria-live="polite">
          {t('ask.composer.chars', { n: value?.length || 0, max: ASK_QUESTION_MAX })}
        </span>
        {pending ? (
          <Button variant="ghost" onClick={onCancel}>
            {t('ask.cancel')}
          </Button>
        ) : null}
        <Button variant="primary" disabled={pending || !value?.trim() || over} onClick={onSend}>
          {t('ask.send')}
        </Button>
      </div>
    </div>
  )
}
