import { t } from '../i18n/index.js'

export const ASK_QUESTION_MAX = 2000

const PROGRESS_KEYS = [
  'ask.progress.searching',
  'ask.progress.checking',
  'ask.progress.verifying',
]

export function progressLabel(index, reducedMotion) {
  if (reducedMotion) return t('ask.progress.searching')
  return t(PROGRESS_KEYS[index % PROGRESS_KEYS.length])
}

export function refusalMessage(code) {
  const key = `ask.refusal.${code}`
  const msg = t(key)
  return msg === key ? t('ask.refusal.unknown') : msg
}

export function droppedReasonLabel(reason) {
  const key = `ask.dropped.${reason}`
  const msg = t(key)
  return msg === key ? t('ask.dropped.default', { reason }) : msg
}

export function buildSuggestedQuestions(summary) {
  if (!summary) return []
  const cs = summary.current_state || {}
  const cancer = summary.cancer_type || t('ask.suggest.thisCancer')
  const alts = cs.alterations || []
  const geneAlt = alts[0]
  const treatments = cs.treatments || []
  const current = [...treatments].reverse().find((x) => x.action === 'started') || treatments[treatments.length - 1]
  const out = []
  if (geneAlt) {
    out.push(
      t('ask.suggest.evidenceGene', {
        gene: geneAlt.gene,
        variant: geneAlt.variant,
        cancer,
      }),
    )
  }
  out.push(t('ask.suggest.trialsFit'))
  if (current?.regimen) {
    out.push(t('ask.suggest.afterRegimen', { regimen: current.regimen }))
  }
  return out.slice(0, 4)
}

export function collectCaseDrugs(summary, threadSources = {}) {
  const names = new Set()
  const cs = summary?.current_state || {}
  for (const tr of cs.treatments || []) {
    if (tr.regimen) names.add(tr.regimen)
  }
  for (const src of Object.values(threadSources)) {
    if (src?.drug) names.add(String(src.drug))
  }
  return [...names].sort((a, b) => a.localeCompare(b))
}

export function trialClinicalTrialsUrl(trialId) {
  const id = String(trialId || '').replace(/^nct:/i, '')
  if (/^NCT\d+/i.test(id)) return `https://clinicaltrials.gov/study/${id}`
  if (trialId) return `https://clinicaltrials.gov/search?term=${encodeURIComponent(trialId)}`
  return null
}

export function formatElapsed(seconds) {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${String(s).padStart(2, '0')}`
}