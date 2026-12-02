import { useState } from 'react'
import { Panel } from '../components/Panel.jsx'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'

export function TranscriptStep({ open, transcript, onUse, onDiscard }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(transcript || '')

  if (!open) return null
  const current = editing ? text : transcript

  return (
    <Panel open={open} onClose={onDiscard} title={t('correction.transcript.title')}>
      <p className="ws-muted">{t('correction.transcript.prompt')}</p>
      {editing ? (
        <textarea
          className="ws-correction-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          aria-label={t('correction.transcript.editLabel')}
        />
      ) : transcript?.trim() ? (
        <p className="ws-correction-transcript">{transcript}</p>
      ) : (
        <p className="ws-correction-transcript ws-muted">{t('correction.transcript.empty')}</p>
      )}
      <div className="ws-correction-transcript-actions">
        <Button variant="ghost" onClick={() => setEditing((v) => !v)}>
          {editing ? t('correction.transcript.doneEdit') : t('correction.transcript.edit')}
        </Button>
        <Button variant="secondary" onClick={onDiscard}>
          {t('correction.transcript.discard')}
        </Button>
        <Button
          variant="primary"
          disabled={!(editing ? text : current)?.trim()}
          onClick={() => onUse(editing ? text : current)}
        >
          {t('correction.transcript.use')}
        </Button>
      </div>
    </Panel>
  )
}