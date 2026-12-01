import {
  AuthError,
  ConflictError,
  ForbiddenError,
  LockedError,
  NetworkError,
  NotFoundError,
  RateLimitError,
  ValidationError,
} from './errors.js'

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

let csrfToken = null
let onUnauthorized = null
let sessionGeneration = 0

export const connectionStore = {
  online: typeof navigator !== 'undefined' ? navigator.onLine : true,
  serverReachable: true,
  listeners: new Set(),
  emit() {
    for (const fn of this.listeners) fn(this)
  },
  subscribe(fn) {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  },
}

if (typeof window !== 'undefined') {
  window.addEventListener('online', () => {
    connectionStore.online = true
    connectionStore.emit()
  })
  window.addEventListener('offline', () => {
    connectionStore.online = false
    connectionStore.serverReachable = false
    connectionStore.emit()
  })
}

export function setCsrfToken(token) {
  csrfToken = token
}

export function getCsrfToken() {
  return csrfToken
}

export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn
}

export function bumpSessionGeneration() {
  sessionGeneration += 1
  return sessionGeneration
}

export function getSessionGeneration() {
  return sessionGeneration
}

function buildUrl(path) {
  if (path.startsWith('http')) return path
  const p = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE}${p}`
}

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

function mapError(status, body, headers) {
  const msg = body?.detail || body?.message || `HTTP ${status}`
  if (status === 401) return new AuthError(msg, { status, body })
  if (status === 403) return new ForbiddenError(msg, { status, body })
  if (status === 404) return new NotFoundError(msg, { status, body })
  if (status === 423) return new LockedError(msg, { status, body })
  if (status === 409) return new ConflictError(msg, { status, body })
  if (status === 429) {
    const retryAfter = Number(headers?.get?.('Retry-After') || body?.retry_after || 0)
    return new RateLimitError(msg, { status, body, retryAfter })
  }
  if (status === 422 || status === 400) {
    return new ValidationError(msg, { status, body, detail: body })
  }
  if (status >= 500) return new NetworkError(msg, { status, body })
  return new NetworkError(msg, { status, body })
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function fetchOnce(method, url, init) {
  try {
    const res = await fetch(url, init)
    connectionStore.serverReachable = true
    connectionStore.emit()
    return res
  } catch (err) {
    connectionStore.serverReachable = false
    connectionStore.emit()
    throw new NetworkError(err.message)
  }
}

export async function request(method, path, { json, form, signal, silent401 = false } = {}) {
  const url = buildUrl(path)
  const headers = { Accept: 'application/json' }
  let body
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(json)
  } else if (form) {
    body = form
  }
  if (UNSAFE.has(method.toUpperCase()) && csrfToken) {
    headers['X-CSRF-Token'] = csrfToken
  }

  const startGen = sessionGeneration
  const init = {
    method,
    credentials: 'include',
    headers,
    body,
    signal,
  }

  const idempotent = method.toUpperCase() === 'GET'
  let attempt = 0
  const maxAttempts = idempotent ? 3 : 1

  while (attempt < maxAttempts) {
    attempt += 1
    try {
      const res = await fetchOnce(method, url, init)
      const ct = res.headers.get('content-type') || ''
      let data = null
      if (ct.includes('application/json')) {
        data = await res.json()
      } else if (res.status !== 204) {
        data = await res.text()
      }

      if (!res.ok) {
        const err = mapError(res.status, data, res.headers)
        if (
          err instanceof AuthError &&
          onUnauthorized &&
          !silent401 &&
          startGen === sessionGeneration
        ) {
          onUnauthorized()
        }
        throw err
      }
      return data
    } catch (err) {
      const retryable =
        idempotent &&
        attempt < maxAttempts &&
        (err instanceof NetworkError || (err.status && err.status >= 500))
      if (!retryable) throw err
      const backoff = 2 ** (attempt - 1) * 200 + Math.random() * 100
      await sleep(backoff)
    }
  }
  throw new NetworkError('Request failed')
}

export const http = {
  get: (path, opts) => request('GET', path, opts),
  post: (path, json, opts) => request('POST', path, { ...opts, json }),
  put: (path, json, opts) => request('PUT', path, { ...opts, json }),
  patch: (path, json, opts) => request('PATCH', path, { ...opts, json }),
  delete: (path, opts) => request('DELETE', path, opts),
}