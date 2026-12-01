const SESSION_KEY = 'ws-correction-draft'

export function readTypedDraft(caseId) {
  if (!caseId || typeof sessionStorage === 'undefined') return ''
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    if (!raw) return ''
    const data = JSON.parse(raw)
    if (data.caseId !== caseId) return ''
    return typeof data.text === 'string' ? data.text : ''
  } catch {
    return ''
  }
}

export function writeTypedDraft(caseId, text) {
  if (!caseId || typeof sessionStorage === 'undefined') return
  try {
    if (!text?.trim()) {
      sessionStorage.removeItem(SESSION_KEY)
      return
    }
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({ caseId, text }))
  } catch {
    /* quota — keep in-memory only */
  }
}

export function clearTypedDraft() {
  if (typeof sessionStorage === 'undefined') return
  try {
    sessionStorage.removeItem(SESSION_KEY)
  } catch {
    /* ignore */
  }
}