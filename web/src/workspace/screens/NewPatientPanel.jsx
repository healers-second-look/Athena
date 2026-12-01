import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Panel } from '../components/Panel.jsx'
import { Button } from '../components/Button.jsx'
import { useToast } from '../components/Toast.jsx'
import { t } from '../i18n/index.js'
import { appendCaseEvent, createCase } from '../data/useResource.js'

const CANCER_SUGGESTIONS = [
  'breast cancer',
  'lung cancer',
  'colorectal',
  'ovarian',
  'other',
]

export function NewPatientPanel({ open, onClose }) {
  const navigate = useNavigate()
  const { toast: pushToast } = useToast()
  const [label, setLabel] = useState('')
  const [cancerType, setCancerType] = useState('')
  const [stage, setStage] = useState('')
  const [age, setAge] = useState('')
  const [primarySite, setPrimarySite] = useState('')
  const [histology, setHistology] = useState('')
  const [question, setQuestion] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const ageNum = age === '' ? null : Number(age)
  const ageInvalid = age !== '' && (Number.isNaN(ageNum) || ageNum < 0 || ageNum > 120)

  const valid = useMemo(
    () => label.trim().length > 0 && cancerType.trim().length > 0 && !ageInvalid,
    [label, cancerType, ageInvalid],
  )

  const reset = () => {
    setLabel('')
    setCancerType('')
    setStage('')
    setAge('')
    setPrimarySite('')
    setHistology('')
    setQuestion('')
  }

  const submit = async () => {
    if (!valid || submitting) return
    setSubmitting(true)
    try {
      const body = {
        label: label.trim(),
        cancer_type: cancerType.trim(),
        stage: stage.trim() || undefined,
        age_years: ageNum,
        primary_site: primarySite.trim() || undefined,
        histology: histology.trim() || undefined,
      }
      const created = await createCase(body)
      if (question.trim()) {
        await appendCaseEvent(created.id, {
          event_type: 'CLINICAL_QUESTION',
          payload: { text: question.trim() },
          occurred_at: new Date().toISOString(),
        })
      }
      pushToast(t('patients.createdToast'), { level: 'info' })
      reset()
      onClose()
      navigate(`/w/cases/${created.id}`)
    } catch {
      pushToast(t('patients.createFailed'), { level: 'caution' })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Panel
      open={open}
      onClose={onClose}
      title={t('patients.newTitle')}
    >
      <div className="ws-form">
        <label className="ws-field">
          <span>{t('patients.field.label')}</span>
          <input value={label} onChange={(e) => setLabel(e.target.value)} required />
          <span className="ws-field__hint">{t('patients.field.labelHint')}</span>
        </label>
        <label className="ws-field">
          <span>{t('patients.field.cancerType')}</span>
          <input value={cancerType} onChange={(e) => setCancerType(e.target.value)} list="ws-cancer-suggestions" required />
          <datalist id="ws-cancer-suggestions">
            {CANCER_SUGGESTIONS.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </label>
        <label className="ws-field">
          <span>{t('patients.field.stage')}</span>
          <input value={stage} onChange={(e) => setStage(e.target.value)} placeholder={t('patients.field.stageExample')} />
        </label>
        <label className="ws-field">
          <span>{t('patients.field.age')}</span>
          <input
            type="number"
            min={0}
            max={120}
            value={age}
            onChange={(e) => setAge(e.target.value)}
            aria-invalid={ageInvalid}
          />
          {ageInvalid ? <span className="ws-field__error">{t('patients.field.ageError')}</span> : null}
        </label>
        <label className="ws-field">
          <span>{t('patients.field.primarySite')}</span>
          <input value={primarySite} onChange={(e) => setPrimarySite(e.target.value)} />
        </label>
        <label className="ws-field">
          <span>{t('patients.field.histology')}</span>
          <input value={histology} onChange={(e) => setHistology(e.target.value)} />
        </label>
        <label className="ws-field">
          <span>{t('patients.field.question')}</span>
          <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={3} />
        </label>
        <div className="ws-form__actions">
          <Button variant="ghost" onClick={onClose}>
            {t('button.cancel')}
          </Button>
          <Button variant="primary" disabled={!valid || submitting} onClick={submit}>
            {t('patients.create')}
          </Button>
        </div>
      </div>
    </Panel>
  )
}