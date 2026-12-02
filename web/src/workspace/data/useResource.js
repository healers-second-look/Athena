import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthError, NetworkError } from '../api/errors.js'
import { http, request } from '../api/http.js'

async function requestMultipart(path, form) {
  return request('POST', path, { form })
}

function cacheKey(path, params) {
  const qs = params
    ? Object.entries(params)
        .filter(([, v]) => v != null && v !== '')
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([k, v]) => `${k}=${v}`)
        .join('&')
    : ''
  return qs ? `${path}?${qs}` : path
}

const inflight = new Map()

async function fetchJson(path, { silent401 } = {}) {
  const existing = inflight.get(path)
  if (existing) return existing
  const promise = http.get(path, { silent401 }).finally(() => inflight.delete(path))
  inflight.set(path, promise)
  return promise
}

function useFetch(path, { enabled = true, silent401 } = {}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(Boolean(enabled && path))
  const [error, setError] = useState(null)
  const [alertLevel, setAlertLevel] = useState(null)
  const gen = useRef(0)
  // Whether data is already shown, kept in a ref: depending on `data` itself
  // would give `load` a new identity after every response, re-run the effect
  // below and refetch forever.
  const hasData = useRef(false)

  const load = useCallback(
    async ({ force = false } = {}) => {
      if (!enabled || !path) return null
      const myGen = ++gen.current
      if (!hasData.current || force) setLoading(true)
      setError(null)
      try {
        const json = await fetchJson(path, { silent401 })
        if (myGen === gen.current) {
          hasData.current = json != null
          setData(json)
          setAlertLevel(null)
        }
        return json
      } catch (err) {
        if (myGen !== gen.current) return null
        if (err instanceof AuthError) {
          setData(null)
        }
        const msg = err instanceof Error ? err.message : String(err)
        setError(new Error(msg))
        setAlertLevel(err instanceof NetworkError ? 'warning' : 'caution')
        throw err
      } finally {
        if (myGen === gen.current) setLoading(false)
      }
    },
    [path, enabled, silent401],
  )

  useEffect(() => {
    load().catch(() => {})
  }, [load])

  const revalidate = useCallback((opts) => load(opts), [load])

  return useMemo(
    () => ({ data, loading, error, alertLevel, revalidate }),
    [data, loading, error, alertLevel, revalidate],
  )
}

export function useCases({ q, filter, cursor, limit = 20 }) {
  const path = useMemo(() => {
    const params = new URLSearchParams()
    if (q) params.set('q', q)
    if (filter && filter !== 'all') params.set('filter', filter)
    if (cursor) params.set('cursor', cursor)
    if (limit) params.set('limit', String(limit))
    const qs = params.toString()
    return `/api/cases${qs ? `?${qs}` : ''}`
  }, [q, filter, cursor, limit])
  return useFetch(path)
}

export function useCase(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}` : null, { enabled: Boolean(caseId) })
}

export function useChanges(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}/changes?since=seen` : null, {
    enabled: Boolean(caseId),
  })
}

export function useTimeline(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}/timeline` : null, { enabled: Boolean(caseId) })
}

export function useProposals(caseId, { status } = {}) {
  const path = useMemo(() => {
    if (!caseId) return null
    const params = new URLSearchParams()
    if (status) params.set('status', status)
    const qs = params.toString()
    return `/api/cases/${caseId}/proposals${qs ? `?${qs}` : ''}`
  }, [caseId, status])
  const result = useFetch(path, { enabled: Boolean(caseId) })
  const { revalidate } = result
  const instance = useRef(Symbol('proposals'))

  // Several screens hold their own copy of a case's proposals (the case strip,
  // the review queue). When one changes them, tell the others to reload so the
  // counts never go stale.
  useEffect(() => {
    if (!caseId) return undefined
    const onChanged = (e) => {
      if (e.detail?.caseId === caseId && e.detail?.from !== instance.current) {
        revalidate({ force: true })
      }
    }
    window.addEventListener(PROPOSALS_CHANGED, onChanged)
    return () => window.removeEventListener(PROPOSALS_CHANGED, onChanged)
  }, [caseId, revalidate])

  const revalidateAndShare = useCallback(
    async (opts) => {
      const out = await revalidate(opts)
      window.dispatchEvent(
        new CustomEvent(PROPOSALS_CHANGED, { detail: { caseId, from: instance.current } }),
      )
      return out
    },
    [caseId, revalidate],
  )
  return useMemo(() => ({ ...result, revalidate: revalidateAndShare }), [result, revalidateAndShare])
}

const PROPOSALS_CHANGED = 'ws-proposals-changed'


export function useDocuments(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}/documents` : null, { enabled: Boolean(caseId) })
}

export function useDocument(documentId) {
  return useFetch(documentId ? `/api/documents/${documentId}` : null, {
    enabled: Boolean(documentId),
  })
}

export function useEventTypeSchema() {
  return useFetch('/api/schema/event-types')
}

export function useProposalCounts(caseId) {
  const { data: proposals, ...rest } = useProposals(caseId)
  const counts = useMemo(() => {
    const items = proposals || []
    let pending = 0
    let conflicts = 0
    for (const p of items) {
      if (p.status === 'pending' || p.status === 'edited') pending += 1
      if (p.conflict && (p.status === 'pending' || p.status === 'edited')) conflicts += 1
    }
    return { pending, conflicts }
  }, [proposals])
  return { ...rest, data: counts, proposals }
}

export async function markCaseSeen(caseId) {
  return http.post(`/api/cases/${caseId}/seen`, {})
}

export async function createCase(body) {
  return http.post('/api/cases', body)
}

export async function appendCaseEvent(caseId, body) {
  return http.post(`/api/cases/${caseId}/events`, body)
}

export async function uploadCaseDocument(caseId, file, fields = {}) {
  const form = new FormData()
  form.append('file', file)
  if (fields.kind_hint) form.append('kind_hint', fields.kind_hint)
  if (fields.known_identifiers) form.append('known_identifiers', fields.known_identifiers)
  if (fields.vision) form.append('vision', fields.vision)
  return requestMultipart(`/api/cases/${caseId}/documents`, form)
}

export async function acceptProposal(proposalId, body = {}) {
  return http.post(`/api/proposals/${proposalId}/accept`, body)
}

export async function rejectProposal(proposalId, body = {}) {
  return http.post(`/api/proposals/${proposalId}/reject`, body)
}

export async function editProposal(proposalId, fields) {
  return http.post(`/api/proposals/${proposalId}/edit`, {
    fields,
    input_mode: 'direct',
  })
}

export async function bulkAcceptProposals(caseId, proposalIds) {
  return http.post(`/api/cases/${caseId}/proposals/accept-bulk`, { proposal_ids: proposalIds })
}

export function documentPageUrl(documentId, pageNumber) {
  return `/api/documents/${documentId}/pages/${pageNumber}`
}

export async function transcribeReviewAudio(caseId, file) {
  const form = new FormData()
  form.append('file', file, 'utterance.webm')
  return requestMultipart(`/api/cases/${caseId}/review/transcribe`, form)
}

export async function interpretReview(caseId, body) {
  return http.post(`/api/cases/${caseId}/review/interpret`, body)
}

export async function applyReviewPlan(caseId, body) {
  return http.post(`/api/cases/${caseId}/review/apply`, body)
}

export function useThreads(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}/threads` : null, { enabled: Boolean(caseId) })
}

export function useThread(threadId) {
  return useFetch(threadId ? `/api/threads/${threadId}` : null, { enabled: Boolean(threadId) })
}

export function useTrials(caseId) {
  return useFetch(caseId ? `/api/cases/${caseId}/trials` : null, { enabled: Boolean(caseId) })
}

export function useAccessPathways(drug) {
  const path = useMemo(() => {
    if (!drug) return null
    const params = new URLSearchParams({ drug, country: 'india' })
    return `/api/access-pathways?${params}`
  }, [drug])
  return useFetch(path, { enabled: Boolean(drug) })
}

export async function askAthena(caseId, body, opts = {}) {
  return http.post(`/api/cases/${caseId}/ask`, body, opts)
}

export async function askGeneral(body, opts = {}) {
  return http.post('/api/research/ask', body, opts)
}
