import { useState } from 'react'
import { Dialog } from '../../../components/Dialog.jsx'
import { t } from '../../../i18n/index.js'

export function MissingDateDialog({ open, onConfirm, onCancel }) {
  const [value, setValue] = useState('')
  const max = new Date().toISOString().slice(0, 10)
  return (
    <Dialog
      open={open}
      title={t('review.date.title')}
      confirmLabel={t('review.date.confirm')}
      onConfirm={() => {
        if (!value) return
        onConfirm(value)
      }}
      onCancel={onCancel}
    >
      <p className="ws-muted">{t('review.date.body')}</p>
      <label className="ws-field">
        <span className="ws-label">{t('review.date.label')}</span>
        <input
          type="date"
          required
          max={max}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
    </Dialog>
  )
}