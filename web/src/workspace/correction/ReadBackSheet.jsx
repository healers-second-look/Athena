import { useEffect, useId, useRef } from 'react'
import { Panel } from '../components/Panel.jsx'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { t } from '../i18n/index.js'
import { planRowId, selectionCount } from './planUtils.js'
import { proposalHeadline } from '../screens/case/review/reviewUtils.js'

function DropAlert({ drop }) {
  const key =
    drop.kind === 'safety' || drop.reason?.includes('safety')
      ? 'correction.readback.dropSafety'
      : 'correction.readback.dropIgnored'
  return (
    <Alert level="caution">{t(key, { detail: drop.detail || drop.reason })}</Alert>
  )
}

function EditRow({ edit, checked, onChange, proposalsById }) {
  const proposal = proposalsById[edit.proposal_id]
  const name =
    proposal?.payload?.name ||
    proposal?.payload?.analyte ||
    proposal?.payload?.scale ||
    t('correction.readback.thisFact')
  return (
    <label className="ws-readback-row">
      <input type="checkbox" checked={checked} onChange={onChange} />
      <span>
        {t('correction.readback.editPrefix', { field: name })}{' '}
        <span className="ws-readback-before">{String(edit.before ?? '')}</span>{' '}
        {t('correction.readback.editTo')}{' '}
        <span className="ws-readback-after">{String(edit.after ?? '')}</span>
      </span>
    </label>
  )
}

export function needsDate(proposal) {
  return Boolean(proposal) && !proposal.occurred_on
}

function todayIso() {
  return new Date().toISOString().slice(0, 10)
}

function AcceptRow({ item, checked, onChange, proposalsById, date, onDate }) {
  const proposal = proposalsById[item.proposal_id]
  const headline = proposal ? proposalHeadline(proposal) : item.proposal_id
  const askDate = checked && needsDate(proposal)
  return (
    <div className="ws-readback-item">
      <label className="ws-readback-row">
        <input type="checkbox" checked={checked} onChange={onChange} />
        <span>{t('correction.readback.accept', { headline })}</span>
      </label>
      {askDate ? (
        <label className="ws-field ws-readback-date">
          <span>{t('correction.readback.dateLabel')}</span>
          <input
            type="date"
            required
            max={todayIso()}
            value={date || ''}
            onChange={(e) => onDate(item.proposal_id, e.target.value)}
          />
        </label>
      ) : null}
    </div>
  )
}

function RejectRow({ item, checked, onChange, proposalsById }) {
  const proposal = proposalsById[item.proposal_id]
  const headline = proposal ? proposalHeadline(proposal) : item.proposal_id
  return (
    <label className="ws-readback-row">
      <input type="checkbox" checked={checked} onChange={onChange} />
      <span>{t('correction.readback.reject', { headline })}</span>
    </label>
  )
}

function NewRow({ item, checked, onChange }) {
  const label = item.fields?.condition || item.fields?.name || item.event_type
  return (
    <label className="ws-readback-row">
      <input type="checkbox" checked={checked} onChange={onChange} />
      <span>{t('correction.readback.newFact', { type: t(`eventType.${item.event_type}`, item.event_type), label })}</span>
    </label>
  )
}

export function ReadBackSheet({
  open,
  onClose,
  plan,
  safetyDrops = [],
  selection,
  proposalsById = {},
  onToggle,
  onConfirm,
  onTryAgain,
  applying,
  acceptDates = {},
  onAcceptDate = () => {},
}) {
  const groupId = useId()
  const focusTrap = useRef(null)

  useEffect(() => {
    if (!open) return
    const root = focusTrap.current
    if (!root) return
    const focusable = root.querySelector('input, button')
    focusable?.focus()
  }, [open])

  if (!plan) return null
  const n = selectionCount(selection, plan)
  const today = todayIso()
  const missingDate = (plan.accept || []).some((a) => {
    if (!selection.has(planRowId('accept', a)) || !needsDate(proposalsById[a.proposal_id])) {
      return false
    }
    const d = acceptDates[a.proposal_id]
    return !d || d > today
  })

  return (
    <Panel open={open} onClose={onClose} title={t('correction.readback.title')}>
      <div className="ws-readback" ref={focusTrap} role="presentation">
        {plan.unclear ? (
          <Alert level="info">
            <p className="ws-readback-alert-text">
              {t('correction.readback.unclear', { text: plan.unclear })}
            </p>
            <div className="ws-readback-alert-action">
              <Button variant="secondary" onClick={onTryAgain}>
                {t('correction.readback.tryAgain')}
              </Button>
            </div>
          </Alert>
        ) : null}
        {(plan.drops || []).map((d, i) => (
          <DropAlert key={`d-${i}`} drop={d} />
        ))}
        {safetyDrops.map((d, i) => (
          <DropAlert key={`s-${i}`} drop={d} />
        ))}
        <div className="ws-readback-rows" role="group" aria-labelledby={groupId}>
          <span id={groupId} className="ws-sr-only">
            {t('correction.readback.checkboxGroup')}
          </span>
          {(plan.edits || []).map((e) => (
            <EditRow
              key={planRowId('edit', e)}
              edit={e}
              proposalsById={proposalsById}
              checked={selection.has(planRowId('edit', e))}
              onChange={() => onToggle(planRowId('edit', e))}
            />
          ))}
          {(plan.accept || []).map((a) => (
            <AcceptRow
              key={planRowId('accept', a)}
              item={a}
              proposalsById={proposalsById}
              checked={selection.has(planRowId('accept', a))}
              onChange={() => onToggle(planRowId('accept', a))}
              date={acceptDates[a.proposal_id]}
              onDate={onAcceptDate}
            />
          ))}
          {(plan.reject || []).map((r) => (
            <RejectRow
              key={planRowId('reject', r)}
              item={r}
              proposalsById={proposalsById}
              checked={selection.has(planRowId('reject', r))}
              onChange={() => onToggle(planRowId('reject', r))}
            />
          ))}
          {(plan.new || []).map((item) => (
            <NewRow
              key={planRowId('new', item)}
              item={item}
              checked={selection.has(planRowId('new', item))}
              onChange={() => onToggle(planRowId('new', item))}
            />
          ))}
        </div>
        {missingDate ? (
          <p className="ws-muted ws-readback-foot">{t('correction.readback.dateNeeded')}</p>
        ) : null}
        <p className="ws-muted ws-readback-foot">{t('correction.readback.foot')}</p>
        <div className="ws-readback-actions">
          <Button variant="secondary" onClick={onClose} disabled={applying}>
            {t('button.cancel')}
          </Button>
          <Button
            variant="primary"
            disabled={n === 0 || applying || missingDate}
            onClick={onConfirm}
          >
            {t('correction.readback.confirm', { count: n })}
          </Button>
        </div>
      </div>
    </Panel>
  )
}