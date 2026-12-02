import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { Spinner } from '../components/Spinner.jsx'
import { EmptyState } from '../components/EmptyState.jsx'
import { NetworkError, ValidationError } from '../api/errors.js'
import { useReducedMotion } from '../hooks/useReducedMotion.js'
import { t } from '../i18n/index.js'
import { askAthena, useThread, useThreads } from '../data/useResource.js'
import { AskAnswer } from './AskAnswer.jsx'
import { AskComposer } from './AskComposer.jsx'
import { GeneralAskPanel } from './GeneralAskPanel.jsx'
import { useAskContext } from './AskContext.jsx'
import {
  ASK_QUESTION_MAX,
  buildSuggestedQuestions,
  formatElapsed,
  progressLabel,
} from './askUtils.js'

function CaseAskPanel({ caseId, summary, fullTab = false }) {
  const { prefill, setPrefill } = useAskContext()
  const reduced = useReducedMotion()
  const { data: threadList, revalidate: refreshThreads } = useThreads(caseId)
  const [threadId, setThreadId] = useState(null)
  const { data: threadDetail, revalidate: refreshThread } = useThread(threadId)
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState(false)
  const [pendingDoctorText, setPendingDoctorText] = useState(null)
  const [progressIx, setProgressIx] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const [localTurns, setLocalTurns] = useState(null)
  const [extraMeta, setExtraMeta] = useState({})
  const [serverAlert, setServerAlert] = useState(null)
  const abortRef = useRef(null)
  const timerRef = useRef(null)

  const suggestions = useMemo(() => buildSuggestedQuestions(summary), [summary])

  useEffect(() => {
    if (prefill) {
      setQuestion(prefill)
      setPrefill('')
    }
  }, [prefill, setPrefill])

  useEffect(() => {
    if (!pending) return undefined
    const id = setInterval(() => setProgressIx((v) => v + 1), 2000)
    return () => clearInterval(id)
  }, [pending])

  useEffect(() => {
    if (!pending) {
      setElapsed(0)
      if (timerRef.current) clearInterval(timerRef.current)
      return undefined
    }
    const started = Date.now()
    timerRef.current = setInterval(() => {
      setElapsed(Math.floor((Date.now() - started) / 1000))
    }, 1000)
    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [pending])

  const turns = useMemo(() => {
    if (localTurns) return localTurns
    return threadDetail?.turns || []
  }, [localTurns, threadDetail])

  const startNew = useCallback(() => {
    setThreadId(null)
    setLocalTurns(null)
    setExtraMeta({})
    setQuestion('')
    setServerAlert(null)
  }, [])

  const send = useCallback(async () => {
    const q = question.trim()
    if (!q || q.length > ASK_QUESTION_MAX) return
    setServerAlert(null)
    setPending(true)
    setPendingDoctorText(q)
    const ac = new AbortController()
    abortRef.current = ac
    try {
      const resp = await askAthena(caseId, { question: q, thread_id: threadId }, { signal: ac.signal })
      setThreadId(resp.thread_id)
      setQuestion('')
      setPendingDoctorText(null)
      const droppedKey = `${resp.thread_id}-${resp.turn?.trace_id || 'last'}`
      setExtraMeta((prev) => ({
        ...prev,
        [droppedKey]: resp.turn?.dropped,
      }))
      setLocalTurns((prev) => {
        const base = prev || threadDetail?.turns || []
        const doctor = { role: 'doctor', text: q, id: `local-doc-${Date.now()}` }
        const athena = {
          role: 'athena',
          text: resp.turn?.claims?.map((c) => c.text).join(' ') || '',
          claims: resp.turn?.claims,
          dropped: resp.turn?.dropped,
          dropped_count: resp.turn?.dropped?.length,
          refusal: resp.turn?.refusal,
          sources: resp.turn?.sources,
          trace_id: resp.turn?.trace_id,
          id: `local-ath-${Date.now()}`,
        }
        return [...base, doctor, athena]
      })
      refreshThreads({ force: true })
      refreshThread({ force: true })
    } catch (err) {
      setPendingDoctorText(null)
      if (err?.name === 'AbortError') return
      if (err instanceof ValidationError) {
        setServerAlert({ level: 'caution', message: err.message })
        return
      }
      if (err instanceof NetworkError && err.status === 503) {
        setServerAlert({ level: 'info', message: t('ask.errors.noModel') })
        return
      }
      setServerAlert({ level: 'caution', message: err.message || t('ask.errors.generic') })
    } finally {
      setPending(false)
      abortRef.current = null
    }
  }, [caseId, question, threadId, refreshThread, refreshThreads, threadDetail?.turns])

  const cancel = useCallback(() => {
    abortRef.current?.abort()
    setPending(false)
    setPendingDoctorText(null)
  }, [])

  const threads = threadList?.items || []

  return (
    <div className={`ws-ask-panel ${fullTab ? 'ws-ask-panel--tab' : ''}`}>
      <p className="ws-ask-panel__caption">{t('ask.caption')}</p>
      <div className="ws-ask-panel__threads">
        <Button variant="ghost" className="ws-btn--sm" onClick={startNew}>
          {t('ask.newQuestion')}
        </Button>
        <ul className="ws-ask-thread-list">
          {threads.map((th) => (
            <li key={th.id}>
              <button
                type="button"
                className={`ws-ask-thread-list__btn ${threadId === th.id ? 'ws-ask-thread-list__btn--active' : ''}`}
                onClick={() => {
                  setThreadId(th.id)
                  setLocalTurns(null)
                  setExtraMeta({})
                }}
              >
                {th.title || t('ask.untitledThread')}
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div
        className="ws-ask-log"
        role="log"
        aria-live="polite"
        aria-relevant="additions"
        aria-label={t('ask.logRegion')}
      >
        {!turns.length && !pendingDoctorText ? (
          <EmptyState message={t('ask.emptyThread')} icon="chat" />
        ) : null}
        {turns.map((turn, idx) => {
          if (turn.role === 'doctor') {
            return (
              <div key={turn.id || `doc-${idx}`} className="ws-ask-bubble ws-ask-bubble--doctor">
                {turn.text}
              </div>
            )
          }
          const metaKey = `${threadId || 'new'}-${turn.trace_id || idx}`
          const dropped = turn.dropped || extraMeta[metaKey]
          return (
            <div key={turn.id || `ath-${idx}`} className="ws-ask-bubble ws-ask-bubble--athena">
              <AskAnswer
                turn={{ ...turn, dropped }}
                traceId={turn.trace_id}
                onRephrase={() => setQuestion(turns[idx - 1]?.text || '')}
              />
            </div>
          )
        })}
        {pendingDoctorText ? (
          <div className="ws-ask-bubble ws-ask-bubble--doctor ws-ask-bubble--pending">{pendingDoctorText}</div>
        ) : null}
        {pending ? (
          <div className="ws-ask-pending" data-testid="ask-pending">
            <Spinner />
            <span>
              {t('ask.waiting', {
                label: progressLabel(progressIx, reduced),
                elapsed: formatElapsed(elapsed),
              })}
            </span>
            <Button variant="ghost" onClick={cancel}>
              {t('ask.cancel')}
            </Button>
          </div>
        ) : null}
      </div>

      {serverAlert ? <Alert level={serverAlert.level}>{serverAlert.message}</Alert> : null}

      <AskComposer
        value={question}
        onChange={setQuestion}
        onSend={send}
        onCancel={cancel}
        pending={pending}
        suggestions={suggestions}
        onSuggestion={(q) => setQuestion(q)}
      />

    </div>
  )
}

export function AskPanel(props) {
  const [mode, setMode] = useState('patient')
  return (
    <div className="ws-ask-modes">
      <div className="ws-ask-mode-toggle" role="group" aria-label={t('ask.logRegion')}>
        {['patient', 'general'].map((m) => (
          <button
            key={m}
            type="button"
            className={`ws-ask-mode-toggle__btn ${mode === m ? 'ws-ask-mode-toggle__btn--on' : ''}`}
            aria-pressed={mode === m}
            onClick={() => setMode(m)}
          >
            {t(`ask.mode.${m}`)}
          </button>
        ))}
      </div>
      {mode === 'general' ? <GeneralAskPanel fullTab={props.fullTab} /> : <CaseAskPanel {...props} />}
    </div>
  )
}
