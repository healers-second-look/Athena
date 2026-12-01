export function titleCase(s) {
  if (!s) return ''
  return s
    .split(/\s+/)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

export function formatPatientSubtitle(cancerType, stage, ageYears) {
  const parts = [titleCase(cancerType)]
  if (stage) parts.push(stage.toUpperCase())
  if (ageYears != null) parts.push(`${ageYears} y`)
  return parts.join(' · ')
}

export function displayCount(n) {
  const v = Number(n) || 0
  if (v > 9) return '9+'
  return String(v)
}