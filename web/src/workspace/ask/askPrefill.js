import { t } from '../i18n/index.js'

export function factQuestion({ gene, variant, cancerType }) {
  return t('ask.prefill.fact', {
    gene: gene || t('ask.suggest.thisGene'),
    variant: variant || '',
    cancer: cancerType || t('ask.suggest.thisCancer'),
  })
}

export function proposalQuestion(proposal, summary) {
  const headline = proposal?.fields
    ? Object.values(proposal.fields).filter(Boolean).join(' ')
    : proposal?.event_type
  return t('ask.prefill.proposal', {
    detail: headline || t('case.strip.notRecorded'),
    cancer: summary?.cancer_type || t('ask.suggest.thisCancer'),
  })
}