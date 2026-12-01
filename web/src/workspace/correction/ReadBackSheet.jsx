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

function AcceptRow({ item, checked, onChange, proposalsById }) {
  const proposal = proposalsById[item.proposal_id]
  const headline = proposal ? proposalHeadline(proposal) : item.proposal_id
  return (
    <label className="ws-readback-row">
      <input type="checkbox" checked={checked} onChange={onChange} />
      <span>{t('correction.readback.accept', { headline })}</span>
    </label>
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
        <p className="ws-muted ws-readback-foot">{t('correction.readback.foot')}</p>
        <div className="ws-readback-actions">
          <Button variant="secondary" onClick={onClose} disabled={applying}>
            {t('button.cancel')}
          </Button>
          <Button
            variant="primary"
            risk="high"
            disabled={n === 0 || applying}
            onClick={onConfirm}
          >
            {t('correction.readback.confirm', { count: n })}
          </Button>
        </div>
      </div>
    </Panel>
  )
}