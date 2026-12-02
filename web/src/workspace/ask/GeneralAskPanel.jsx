import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert } from '../components/Alert.jsx'
import { Button } from '../components/Button.jsx'
import { Spinner } from '../components/Spinner.jsx'
import { EmptyState } from '../components/EmptyState.jsx'
import { NetworkError, ValidationError } from '../api/errors.js'
import { t } from '../i18n/index.js'
import { askGeneral } from '../data/useResource.js'
import { AskAnswer } from './AskAnswer.jsx'
import { AskComposer } from './AskComposer.jsx'
import { formatElapsed } from './askUtils.js'

const SUGGESTIONS = ['ask.general.s1', 'ask.general.s2', 'ask.general.s3']

// A general question is not about any patient: nothing from the chart is sent, and the
// answer is a cited summary of PubMed abstracts rather than verified graph evidence.
export function GeneralAskPanel({ fullTab = false }) {
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState([])
  const [pending, setPending] = useState(false)
  const [pendingText, setPendingText] = useState(null)
  const [elapsed, setElapsed] = useState(0)
  const [alert, setAlert] = useState(null)
  const abortRef = useRef(null)

  useEffect(() => {
    if (!pending) {
      setElapsed(0)
      return undefined
    }
    const started = Date.now()
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000)
    return () => clearInterval(id)
  }, [pending])

  const send = useCallback(async () => {
    const q = question.trim()
    if (!q) return
    setAlert(null)
    setPending(true)
    setPendingText(q)
    const ac = new AbortController()
    abortRef.current = ac
    try {
      const resp = await askGeneral({ question: q }, { signal: ac.signal })
      setQuestion('')
      setTurns((prev) => [
        ...prev,
        { role: 'doctor', text: q, id: `g-doc-${Date.now()}` },
        {
          role: 'athena',
          claims: resp.turn?.claims,
          dropped: resp.turn?.dropped,
          refusal: resp.turn?.refusal,
          sources: resp.turn?.sources,
          trace_id: resp.turn?.trace_id,
          pubmedQuery: resp.pubmed_query,
          id: `g-ath-${Date.now()}`,
        },
      ])
    } catch (err) {
      if (err?.name === 'AbortError') return
      if (err instanceof ValidationError) {
        setAlert({ level: 'caution', message: err.message })
      } else if (err instanceof NetworkError && err.status === 503) {
        setAlert({ level: 'info', message: err.message || t('ask.errors.pubmed') })
      } else {
        setAlert({ level: 'caution', message: err?.message || t('ask.errors.generic') })
      }
    } finally {
      setPending(false)
      setPendingText(null)
      abortRef.current = null
    }
  }, [question])

  const cancel = useCallback(() => {
    abortRef.current?.abort()
    setPending(false)
    setPendingText(null)
  }, [])

  return (
    <div className={`ws-ask-panel ${fullTab ? 'ws-ask-panel--tab' : ''}`}>
      <Alert level="info">{t('ask.general.banner')}</Alert>
      <div className="ws-ask-log" role="log" aria-live="polite" aria-label={t('ask.logRegion')}>
        {!turns.length && !pendingText ? <EmptyState message={t('ask.general.empty')} icon="chat" /> : null}
        {turns.map((turn, idx) =>
          turn.role === 'doctor' ? (
            <div key={turn.id} className="ws-ask-bubble ws-ask-bubble--doctor">
              {turn.text}
            </div>
          ) : (
            <div key={turn.id} className="ws-ask-bubble ws-ask-bubble--athena">
              <AskAnswer
                turn={turn}
                traceId={turn.trace_id}
                onRephrase={() => setQuestion(turns[idx - 1]?.text || '')}
              />
              {turn.pubmedQuery ? (
                <p className="ws-muted">{t('ask.general.query', { query: turn.pubmedQuery })}</p>
              ) : null}
            </div>
          ),
        )}
        {pendingText ? (
          <div className="ws-ask-bubble ws-ask-bubble--doctor ws-ask-bubble--pending">{pendingText}</div>
        ) : null}
        {pending ? (
          <div className="ws-ask-pending" data-testid="general-ask-pending">
            <Spinner />
            <span>{t('ask.general.waiting', { elapsed: formatElapsed(elapsed) })}</span>
            <Button variant="ghost" onClick={cancel}>
              {t('ask.cancel')}
            </Button>
          </div>
        ) : null}
      </div>
      {alert ? <Alert level={alert.level}>{alert.message}</Alert> : null}
      <AskComposer
        value={question}
        onChange={setQuestion}
        onSend={send}
        onCancel={cancel}
        pending={pending}
        suggestions={SUGGESTIONS.map((k) => t(k))}
        onSuggestion={(q) => setQuestion(q)}
        label={t('ask.general.label')}
        placeholder={t('ask.general.placeholder')}
      />
    </div>
  )
}
