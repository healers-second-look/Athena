const STORAGE_KEY = 'athena_server_url'
const DEFAULT_SERVER = 'http://localhost:8000'

function normalizeServer(raw) {
  let s = String(raw || '').trim()
  if (!s) return null
  if (!/^https?:\/\//i.test(s)) s = `http://${s}`
  return s.replace(/\/+$/, '')
}

function setStatus(el, message, isError = false) {
  el.textContent = message || ''
  el.classList.toggle('error', Boolean(isError))
}

function loadSaved() {
  try {
    return localStorage.getItem(STORAGE_KEY) || DEFAULT_SERVER
  } catch {
    return DEFAULT_SERVER
  }
}

function saveServer(url) {
  try {
    localStorage.setItem(STORAGE_KEY, url)
  } catch {
    /* ignore quota */
  }
}

async function validateServer(base) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 12000)
  try {
    const res = await fetch(`${base}/api/auth/me`, {
      method: 'GET',
      credentials: 'include',
      signal: controller.signal,
    })
    if (res.status === 401 || res.status === 403 || res.status === 200) {
      return true
    }
    throw new Error(`unexpected_${res.status}`)
  } finally {
    clearTimeout(timer)
  }
}

function setupLongPress(brand, onLongPress) {
  let timer = null
  const start = () => {
    timer = setTimeout(() => onLongPress(), 900)
  }
  const cancel = () => {
    if (timer) clearTimeout(timer)
    timer = null
  }
  brand.addEventListener('pointerdown', start)
  brand.addEventListener('pointerup', cancel)
  brand.addEventListener('pointerleave', cancel)
  brand.addEventListener('pointercancel', cancel)
  brand.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onLongPress()
    }
  })
}

function goLauncherHome() {
  if (window.location.href !== window.location.origin + '/') {
    window.location.href = '/'
  }
}

if (window.Capacitor?.App) {
  window.Capacitor.App.addListener('appUrlOpen', ({ url }) => {
    if (url && url.startsWith('athena://settings')) {
      goLauncherHome()
    }
  })
}

document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('connect-form')
  const input = document.getElementById('server')
  const status = document.getElementById('status')
  const btn = document.getElementById('connect-btn')
  const brand = document.getElementById('brand')

  input.value = loadSaved()

  setupLongPress(brand, () => {
    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
    input.value = DEFAULT_SERVER
    setStatus(status, 'Server cleared. Enter a new address.')
  })

  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    const base = normalizeServer(input.value)
    if (!base) {
      setStatus(status, 'Enter a server address.', true)
      return
    }
    btn.disabled = true
    setStatus(status, 'Checking server…')
    try {
      await validateServer(base)
      saveServer(base)
      setStatus(status, 'Connected. Opening workspace…')
      window.location.href = `${base}/w`
    } catch {
      setStatus(
        status,
        'Could not reach that server. Check the URL and network.',
        true,
      )
    } finally {
      btn.disabled = false
    }
  })
})