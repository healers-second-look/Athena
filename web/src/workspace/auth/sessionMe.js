import { http } from '../api/http.js'

let bootstrapMePromise = null

/** One shared /api/auth/me for initial session probe (StrictMode-safe). */
export function fetchBootstrapMe() {
  // Share only an in-flight request (StrictMode double mount). Never hand out a
  // settled answer: a 401 from before sign-in must not be reused afterwards.
  if (!bootstrapMePromise) {
    bootstrapMePromise = http.get('/api/auth/me', { silent401: true }).finally(() => {
      bootstrapMePromise = null
    })
  }
  return bootstrapMePromise
}

export function resetBootstrapMeForTests() {
  bootstrapMePromise = null
}