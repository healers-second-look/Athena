import { useRef } from 'react'
import { Card } from '../../../components/Card.jsx'
import { Button } from '../../../components/Button.jsx'
import { Icon } from '../../../components/Icon.jsx'
import { useReducedMotion } from '../../../hooks/useReducedMotion.js'
import { useMediaQuery } from '../../../hooks/useMediaQuery.js'
import { t } from '../../../i18n/index.js'
import { IconButton } from '../../../components/IconButton.jsx'
import { useAskContext } from '../../../ask/AskContext.jsx'
import { proposalQuestion } from '../../../ask/askPrefill.js'
import { useCase } from '../../../data/useResource.js'
import {
  cardShowsVerified,
  effectiveLowConfidenceFields,
  isLowRisk,
  proposalHeadline,
  provenanceLabel,
} from './reviewUtils.js'

function VerifiedBadge({ proposal }) {
  return cardShowsVerified(proposal) ? (
    <span className="ws-verified-chip">{t('review.card.verified')}</span>
  ) : (
    <span className="ws-unverified-chip">{t('review.card.unverified')}</span>
  )
}

function useSwipeActions({ enabled, onAccept, onReject }) {
  const reduced = useReducedMotion()
  const startX = useRef(null)
  const offset = useRef(0)
  const elRef = useRef(null)

  const onPointerDown = (e) => {
    if (!enabled || e.pointerType === 'mouse') return
    startX.current = e.clientX
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  const onPointerMove = (e) => {
    if (!enabled || startX.current == null) return
    const dx = e.clientX - startX.current
    const w = e.currentTarget.offsetWidth || 1
    offset.current = Math.max(-w * 0.35, Math.min(w * 0.35, dx))
    if (elRef.current && !reduced) {
      elRef.current.style.transform = `translateX(${offset.current}px)`
    }
  }

  const onPointerUp = (e) => {
    if (!enabled || startX.current == null) return
    const w = e.currentTarget.offsetWidth || 1
    const dx = e.clientX - startX.current
    if (elRef.current) elRef.current.style.transform = ''
    if (dx > w * 0.3) onAccept?.()
    if (dx < -w * 0.3) onReject?.()
    startX.current = null
    offset.current = 0
  }

  return { elRef, onPointerDown, onPointerMove, onPointerUp, swipeEnabled: enabled }
}

export function ProposalCard({
  proposal,
  caseId,
  selected,
  sourceViewed,
  onSelect,
  onAccept,
  onEdit,
  onReject,
  onCompare,
}) {
  const { openAsk, setRailOpen } = useAskContext()
  const { data: summary } = useCase(caseId)
  const touch = useMediaQuery('(hover: none) and (pointer: coarse)')
  const low = isLowRisk(proposal)
  const acceptBlocked = !low && !sourceViewed
  const lowFields = effectiveLowConfidenceFields(proposal)

  const swipe = useSwipeActions({
    enabled: touch && low,
    onAccept: () => onAccept(proposal, true),
    onReject: () => onReject(proposal, low),
  })

  return (
    <div className="ws-proposal-card-wrap" ref={swipe.elRef}>
      {touch && low ? (
        <div className="ws-proposal-swipe-hint ws-proposal-swipe-hint--accept" aria-hidden>
          {t('review.action.accept')}
        </div>
      ) : null}
      {touch && low ? (
        <div className="ws-proposal-swipe-hint ws-proposal-swipe-hint--reject" aria-hidden>
          {t('review.action.reject')}
        </div>
      ) : null}
      <Card
        as="div"
        className={`ws-proposal-card ${selected ? 'ws-proposal-card--selected' : ''} ${low ? 'ws-proposal-card--low' : ''}`}
        role="option"
        aria-selected={selected}
        tabIndex={selected ? 0 : -1}
        onClick={() => onSelect(proposal)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onSelect(proposal)
          }
        }}
        onPointerDown={swipe.onPointerDown}
        onPointerMove={swipe.onPointerMove}
        onPointerUp={swipe.onPointerUp}
        onPointerCancel={swipe.onPointerUp}
      >
        <h3 className="ws-proposal-card__headline">{proposalHeadline(proposal)}</h3>
        <div className="ws-proposal-card__meta">
          <span className="ws-chip ws-chip--ghost">{provenanceLabel(proposal)}</span>
          <VerifiedBadge proposal={proposal} />
          {caseId ? (
            <IconButton
              className="ws-ask-about"
              icon="chat"
              label={t('ask.aboutThis')}
              onClick={(e) => {
                e.stopPropagation()
                openAsk({ question: proposalQuestion(proposal, summary), mode: 'rail' })
                setRailOpen(true)
              }}
            />
          ) : null}
        </div>
        {lowFields.length ? (
          <p className="ws-helper ws-helper--caution">
            {t('review.card.lowConfidence', { fields: lowFields.join(', ') })}
          </p>
        ) : null}
        {proposal.conflict ? (
          <p className="ws-proposal-card__conflict">
            <Icon name="warning" /> {t('review.card.conflict')}
            <Button
              variant="ghost"
              size="sm"
              onClick={(e) => {
                e.stopPropagation()
                onCompare?.(proposal)
              }}
            >
              {t('review.card.compare')}
            </Button>
          </p>
        ) : null}
        <p className="ws-proposal-card__date">
          {proposal.occurred_on ? (
            t('review.card.date', { date: proposal.occurred_on })
          ) : (
            <span className="ws-helper ws-helper--caution">{t('review.card.noDate')}</span>
          )}
        </p>
        {proposal.status === 'edited' ? <p className="ws-muted">{t('review.card.editedByYou')}</p> : null}
        <div className="ws-proposal-card__actions">
          <Button
            variant="primary"
            size="sm"
            disabled={acceptBlocked}
            title={acceptBlocked ? t('review.card.viewSourceFirst') : undefined}
            onClick={(e) => {
              e.stopPropagation()
              onAccept(proposal, low)
            }}
          >
            {t('review.action.accept')}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(proposal)
            }}
          >
            {t('review.action.edit')}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onReject(proposal, low)
            }}
          >
            {t('review.action.reject')}
          </Button>
        </div>
      </Card>
    </div>
  )
}