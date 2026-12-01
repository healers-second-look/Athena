import { http } from '../api/http.js'

let bootstrapMePromise = null

/** One shared /api/auth/me for initial session probe (StrictMode-safe). */
export function fetchBootstrapMe() {
  if (!bootstrapMePromise) {
    bootstrapMePromise = http.get('/api/auth/me', { silent401: true })
  }
  return bootstrapMePromise
}

export function resetBootstrapMeForTests() {
  bootstrapMePromise = null
}