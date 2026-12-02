import { useEffect, useMemo, useState } from 'react'
import { Panel } from '../../../components/Panel.jsx'
import { Button } from '../../../components/Button.jsx'
import { Alert } from '../../../components/Alert.jsx'
import { t } from '../../../i18n/index.js'
import { editProposal, useEventTypeSchema } from '../../../data/useResource.js'
import { ValidationError } from '../../../api/errors.js'

function plausibilityWarn(eventType, field, value) {
  if (eventType === 'LAB_RESULT' && field === 'value') {
    const n = Number(value)
    if (!Number.isNaN(n) && (n < 3 || n > 25)) {
      return t('review.edit.plausibilityLab')
    }
  }
  return null
}

export function EditProposalPanel({ open, onClose, proposal, onSaved: onSavedProp }) {
  const { data: schema } = useEventTypeSchema()
  const spec = useMemo(
    () => schema?.find((s) => s.event_type === proposal?.event_type),
    [schema, proposal?.event_type],
  )
  const [values, setValues] = useState({})
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (proposal?.payload) setValues({ ...proposal.payload })
  }, [proposal?.id, proposal?.payload])

  if (!proposal) return null

  const changed = Object.keys(values).filter((k) => values[k] !== proposal.payload?.[k])

  const save = async () => {
    setSaving(true)
    setErrors({})
    try {
      const updated = await editProposal(proposal.id, values)
      onSavedProp?.(updated)
      onClose()
    } catch (err) {
      if (err instanceof ValidationError && err.detail?.detail) {
        setErrors({ _form: String(err.detail.detail) })
      } else {
        setErrors({ _form: err?.message || t('review.edit.failed') })
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <Panel open={open} onClose={onClose} title={t('review.edit.title')}>
      {errors._form ? <Alert level="caution">{errors._form}</Alert> : null}
      <div className="ws-edit-form">
        {(spec?.fields || []).map((field) => {
          const val = values[field.name] ?? ''
          const warn = plausibilityWarn(proposal.event_type, field.name, val)
          return (
            <label key={field.name} className="ws-field">
              <span className="ws-label">
                {field.name}
                {field.required ? ' *' : ''}
                {field.unit_hint ? ` (${field.unit_hint})` : ''}
              </span>
              {field.kind === 'enum' ? (
                <select
                  value={val}
                  onChange={(e) => setValues((v) => ({ ...v, [field.name]: e.target.value }))}
                >
                  <option value="">—</option>
                  {(field.enum || []).map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              ) : field.kind === 'date' ? (
                <input
                  type="date"
                  value={val}
                  onChange={(e) => setValues((v) => ({ ...v, [field.name]: e.target.value }))}
                />
              ) : (
                <input
                  type={field.kind === 'number' || field.kind === 'integer' ? 'number' : 'text'}
                  value={val}
                  min={field.min}
                  max={field.max}
                  onChange={(e) => setValues((v) => ({ ...v, [field.name]: e.target.value }))}
                />
              )}
              {warn ? <span className="ws-helper ws-helper--caution">{warn}</span> : null}
            </label>
          )
        })}
      </div>
      {changed.length ? (
        <div className="ws-edit-summary">
          <h3>{t('review.edit.summary')}</h3>
          <ul>
            {changed.map((k) => (
              <li key={k}>
                {k}: {String(proposal.payload?.[k])} → {String(values[k])}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <Button variant="primary" loading={saving} onClick={save} disabled={!changed.length}>
        {t('review.edit.save')}
      </Button>
    </Panel>
  )
}