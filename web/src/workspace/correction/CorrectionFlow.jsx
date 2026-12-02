import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { StickyActionBar } from '../components/StickyActionBar.jsx'
import { Alert } from '../components/Alert.jsx'
import { useToast } from '../components/Toast.jsx'
import { t } from '../i18n/index.js'
import { ConflictError, NetworkError, ValidationError } from '../api/errors.js'
import {
  applyReviewPlan,
  interpretReview,
  transcribeReviewAudio,
} from '../data/useResource.js'
import { clearTypedDraft, readTypedDraft, writeTypedDraft } from './correctionStorage.js'
import {
  defaultSelection,
  filterPlanBySelection,
  hasActionablePlan,
  proposalIdsForInterpret,
  selectionCount,
} from './planUtils.js'
import { CorrectionBar } from './CorrectionBar.jsx'
import { TranscriptStep } from './TranscriptStep.jsx'
import { ReadBackSheet } from './ReadBackSheet.jsx'
import { useVoiceRecorder } from '../voice/useVoiceRecorder.js'

export function CorrectionFlow({
  caseId,
  filteredProposals,
  selectedId,
  proposals,
  onApplied,
  expanded: expandedProp,
  onExpandChange,
}) {
  const [expanded, setExpanded] = useState(Boolean(expandedProp))
  const [typedText, setTypedText] = useState(() => readTypedDraft(caseId))
  const [transcriptOpen, setTranscriptOpen] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [inputMode, setInputMode] = useState('typed')
  const [instruction, setInstruction] = useState('')
  const [plan, setPlan] = useState(null)
  const [acceptDates, setAcceptDates] = useState({})
  // A new plan starts with no dates filled in.
  useEffect(() => setAcceptDates({}), [plan])
  const [safetyDrops, setSafetyDrops] = useState([])
  const [selection, setSelection] = useState(() => new Set())
  const [readBackOpen, setReadBackOpen] = useState(false)
  const [interpreting, setInterpreting] = useState(false)
  const [interpretStarted, setInterpretStarted] = useState(0)
  const [interpretElapsed, setInterpretElapsed] = useState(0)
  const [applying, setApplying] = useState(false)
  const [liveMessage, setLiveMessage] = useState('')
  const [pendingBlob, setPendingBlob] = useState(null)
  const [flowAlert, setFlowAlert] = useState(null)
  const { toast } = useToast()
  const inputRef = useRef(null)
  const toggleRef = useRef(false)
  const proposalsById = useMemo(() => Object.fromEntries((proposals || []).map((p) => [p.id, p])), [proposals])

  const onBlobReady = useCallback(({ blob }) => {
    setPendingBlob(blob)
  }, [])

  const voice = useVoiceRecorder({ onBlobReady })
  const [level, setLevel] = useState(0)

  useEffect(() => {
    if (voice.state.phase !== 'recording' || !voice.sampleLevel) return
    let frame
    const tick = () => {
      setLevel(voice.sampleLevel())
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [voice])

  useEffect(() => {
    writeTypedDraft(caseId, typedText)
  }, [caseId, typedText])

  useEffect(() => {
    if (!interpreting || !interpretStarted) return
    const iv = setInterval(() => {
      setInterpretElapsed(Math.floor((Date.now() - interpretStarted) / 1000))
    }, 500)
    return () => clearInterval(iv)
  }, [interpreting, interpretStarted])

  const proposalIds = useMemo(
    () => proposalIdsForInterpret(filteredProposals, selectedId, proposals),
    [filteredProposals, proposals, selectedId],
  )

  const runInterpret = useCallback(
    async (text, mode) => {
      setInterpreting(true)
      setInterpretStarted(Date.now())
      setFlowAlert(null)
      setLiveMessage(t('correction.interpreting.live'))
      try {
        const res = await interpretReview(caseId, {
          instruction: text.slice(0, 1000),
          proposal_ids: proposalIds,
          input_mode: mode,
        })
        const p = res.plan
        setPlan(p)
        setSafetyDrops(res.safety_drops || [])
        setSelection(defaultSelection(p))
        setReadBackOpen(true)
        setInstruction(text)
        setInputMode(mode)
        clearTypedDraft()
        setTypedText('')
      } catch (err) {
        if (err instanceof ValidationError) {
          const msg =
            typeof err.body?.detail === 'string'
              ? err.body.detail
              : err.message
          setFlowAlert({ level: 'caution', text: msg })
        } else if (err instanceof NetworkError) {
          setFlowAlert({ level: 'caution', text: t('correction.error.noModel') })
        } else {
          setFlowAlert({ level: 'warning', text: err.message })
        }
      } finally {
        setInterpreting(false)
        setLiveMessage('')
      }
    },
    [caseId, proposalIds],
  )

  const uploadVoice = useCallback(
    async (blob) => {
      setLiveMessage(t('correction.transcribing.live'))
      try {
        const res = await transcribeReviewAudio(caseId, blob)
        setTranscript(res.text || '')
        setTranscriptOpen(true)
        setInputMode('voice')
        setPendingBlob(null)
      } catch (err) {
        voice.dispatch({ type: 'UPLOAD_FAIL', pendingRetry: { kind: 'voice', blob } })
        // 503: the server is up but its speech model isn't. Don't call that a
        // connection problem; point to typing, which still works.
        const speechDown = err?.status === 503
        setFlowAlert({
          level: speechDown ? 'caution' : 'warning',
          text: t(speechDown ? 'correction.speech.unavailable' : 'correction.network.retry'),
        })
      } finally {
        setLiveMessage('')
        voice.dispatch({ type: 'UPLOAD_OK' })
      }
    },
    [caseId, voice],
  )

  useEffect(() => {
    if (pendingBlob) uploadVoice(pendingBlob)
  }, [pendingBlob, uploadVoice])

  const submitTyped = useCallback(() => {
    const text = typedText.trim()
    if (!text) return
    setInputMode('typed')
    runInterpret(text, 'typed')
  }, [typedText, runInterpret])

  const micDown = useCallback(() => {
    toggleRef.current = false
    if (voice.state.phase === 'idle' || voice.state.phase === 'error') {
      voice.beginRecording()
      setLiveMessage(t('correction.mic.started'))
    }
  }, [voice])

  const micUp = useCallback(() => {
    if (voice.state.phase === 'recording') {
      voice.dispatch({ type: 'STOP_REQUEST' })
      setLiveMessage(t('correction.transcribing.live'))
    }
  }, [voice])

  const micToggle = useCallback(() => {
    if (toggleRef.current) return
    toggleRef.current = true
    if (voice.state.phase === 'recording') {
      voice.dispatch({ type: 'STOP_REQUEST' })
    } else if (voice.state.phase === 'idle') {
      voice.beginRecording()
    }
  }, [voice])

  const toggleRow = useCallback((id) => {
    setSelection((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  }, [])

  const confirmApply = useCallback(async () => {
    if (!plan) return
    const filtered = filterPlanBySelection(plan, selection)
    setApplying(true)
    try {
      const accept_dates = {}
      for (const a of filtered.accept || []) {
        if (acceptDates[a.proposal_id]) accept_dates[a.proposal_id] = `${acceptDates[a.proposal_id]}T00:00:00Z`
      }
      const res = await applyReviewPlan(caseId, { plan: filtered, input_mode: inputMode, accept_dates })
      const errors = (res.results || []).filter((r) => r.status !== 'ok')
      if (errors.length) {
        toast(t('correction.apply.partial', { count: errors.length }), { level: 'warning' })
        return
      }
      toast(t('correction.apply.done', { count: selectionCount(selection, plan) }))
      setPlan(null)
      setReadBackOpen(false)
      onApplied?.()
    } catch (err) {
      if (err instanceof ConflictError) {
        setFlowAlert({ level: 'info', text: t('correction.stale') })
        setReadBackOpen(false)
        await runInterpret(instruction, inputMode)
        return
      }
      if (err instanceof ValidationError) {
        setFlowAlert({ level: 'caution', text: String(err.message) })
        return
      }
      toast(t('correction.apply.failed'), { level: 'warning' })
    } finally {
      setApplying(false)
    }
  }, [acceptDates, caseId, instruction, inputMode, onApplied, plan, runInterpret, selection, toast])

  const retry = useCallback(() => {
    const pr = voice.state.pendingRetry
    if (pr?.blob) uploadVoice(pr.blob)
    else if (typedText.trim()) submitTyped()
  }, [submitTyped, typedText, uploadVoice, voice.state.pendingRetry])

  useEffect(() => {
    const onKey = (e) => {
      const tag = e.target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || e.target?.isContentEditable) return
      if (e.key === 'v' || e.key === 'V') {
        if (e.type === 'keydown' && !e.repeat) micDown()
        if (e.type === 'keyup') micUp()
      }
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('keyup', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('keyup', onKey)
    }
  }, [micDown, micUp])

  useEffect(() => {
    if (expandedProp) setExpanded(true)
  }, [expandedProp])

  const stickyVisible = plan && hasActionablePlan(plan) && !readBackOpen
  const alertKey = voice.state.errorKey

  if (!expanded) return null

  return (
    <>
      {interpreting ? (
        <div className="ws-correction-interpreting" aria-busy="true">
          <Alert level="info">
            {t('correction.interpreting')}
            {interpretElapsed > 0 ? ` · ${t('review.upload.elapsed', { seconds: interpretElapsed })}` : ''}
          </Alert>
        </div>
      ) : null}
      {flowAlert ? <Alert level={flowAlert.level}>{flowAlert.text}</Alert> : null}
      <CorrectionBar
        typedText={typedText}
        onTypedChange={setTypedText}
        onTypedSubmit={submitTyped}
        onMicDown={micDown}
        onMicUp={micUp}
        onMicToggle={micToggle}
        recording={voice.state.phase === 'recording'}
        recordingSeconds={voice.state.elapsedS}
        level={level}
        showCountdown={voice.showCountdown}
        remainingS={120 - voice.state.elapsedS}
        micPressed={voice.state.phase === 'recording'}
        alertKey={alertKey}
        onRetry={retry}
        retryVisible={Boolean(voice.state.pendingRetry)}
        liveMessage={liveMessage}
        inputRef={inputRef}
      />
      <TranscriptStep
        open={transcriptOpen}
        transcript={transcript}
        onDiscard={() => {
          setTranscriptOpen(false)
          setTranscript('')
          voice.dispatch({ type: 'DISCARD' })
        }}
        onUse={(text) => {
          setTranscriptOpen(false)
          runInterpret(text, inputMode === 'voice' ? 'voice' : 'typed')
        }}
      />
      <ReadBackSheet
        open={readBackOpen}
        onClose={() => setReadBackOpen(false)}
        plan={plan}
        safetyDrops={safetyDrops}
        selection={selection}
        proposalsById={proposalsById}
        onToggle={toggleRow}
        onConfirm={confirmApply}
        acceptDates={acceptDates}
        onAcceptDate={(pid, value) => setAcceptDates((prev) => ({ ...prev, [pid]: value }))}
        onTryAgain={() => {
          setReadBackOpen(false)
          setPlan(null)
        }}
        applying={applying}
      />
      <StickyActionBar
        visible={stickyVisible}
        count={selectionCount(selection, plan)}
        messageKey="correction.sticky"
        actionKey="correction.sticky.action"
        onAction={() => setReadBackOpen(true)}
      />
    </>
  )
}

export function useCorrectionExpand() {
  const [open, setOpen] = useState(false)
  return { open, setOpen }
}