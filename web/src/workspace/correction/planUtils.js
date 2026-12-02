const MAX_IDS = 50

const PENDING = new Set(['pending', 'edited'])

/**
 * Facts a correction may act on: the pending ones in view, or every pending
 * fact when the current filter shows none (e.g. "Ready" right after a bulk accept).
 */
export function proposalIdsForInterpret(filtered, selectedId, all = []) {
  const inView = (filtered || []).filter((p) => !p.status || PENDING.has(p.status))
  const list = inView.length ? inView : (all || []).filter((p) => !p.status || PENDING.has(p.status))
  if (list.length <= MAX_IDS) return list.map((p) => p.id)
  const docId = list.find((p) => p.id === selectedId)?.document_id
  const sameDoc = docId ? list.filter((p) => p.document_id === docId) : list
  const slice = sameDoc.slice(0, MAX_IDS)
  return slice.map((p) => p.id)
}

export function planRowId(kind, item) {
  if (kind === 'edit') return `edit:${item.proposal_id}:${item.field}`
  if (kind === 'accept') return `accept:${item.proposal_id}`
  if (kind === 'reject') return `reject:${item.proposal_id}`
  if (kind === 'new') return `new:${item.event_type}:${JSON.stringify(item.fields)}`
  return `${kind}:${item.id || item.detail || ''}`
}

export function allSelectableRowIds(plan) {
  if (!plan) return []
  const rows = []
  for (const e of plan.edits || []) rows.push(planRowId('edit', e))
  for (const a of plan.accept || []) rows.push(planRowId('accept', a))
  for (const r of plan.reject || []) rows.push(planRowId('reject', r))
  for (const n of plan.new || []) rows.push(planRowId('new', n))
  return rows
}

export function defaultSelection(plan) {
  return new Set(allSelectableRowIds(plan))
}

export function filterPlanBySelection(plan, selected) {
  const sel = selected instanceof Set ? selected : new Set(selected)
  return {
    ...plan,
    edits: (plan.edits || []).filter((e) => sel.has(planRowId('edit', e))),
    accept: (plan.accept || []).filter((a) => sel.has(planRowId('accept', a))),
    reject: (plan.reject || []).filter((r) => sel.has(planRowId('reject', r))),
    new: (plan.new || []).filter((n) => sel.has(planRowId('new', n))),
    unclear: plan.unclear,
    drops: plan.drops,
    proposal_ids: plan.proposal_ids,
    plan_token: plan.plan_token,
  }
}

export function selectionCount(selected, plan) {
  if (!plan) return 0
  return allSelectableRowIds(plan).filter((id) => selected.has(id)).length
}

export function hasActionablePlan(plan) {
  return (
    (plan?.edits?.length || 0) +
      (plan?.accept?.length || 0) +
      (plan?.reject?.length || 0) +
      (plan?.new?.length || 0) >
    0
  )
}