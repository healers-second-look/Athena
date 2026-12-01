import en from './locales/en.json'

const catalogs = { en }

let locale = 'en'

export function setLocale(next) {
  if (catalogs[next]) locale = next
}

function getTemplate(key) {
  const table = catalogs[locale] || en
  return table[key] ?? key
}

export function t(key, vars) {
  let s = getTemplate(key)
  if (!vars) return s
  for (const [k, v] of Object.entries(vars)) {
    s = s.replaceAll(`{{${k}}}`, String(v))
  }
  return s
}

export function plural(key, count, vars = {}) {
  const base = t(key, { ...vars, count })
  return base
}

export function Trans({ k, vars }) {
  return t(k, vars)
}