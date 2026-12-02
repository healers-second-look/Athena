import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import { usePersistentState } from '../hooks/usePersistentState.js'

const AskContext = createContext(null)

export function AskProvider({ children, compact }) {
  const [railOpen, setRailOpen] = usePersistentState('ws-ask-rail-open', false)
  const [prefill, setPrefill] = useState('')

  const openAsk = useCallback(({ question = '', mode = 'rail' } = {}) => {
    if (question) setPrefill(question)
    if (!compact && mode !== 'tab') setRailOpen(true)
  }, [compact])

  const value = useMemo(
    () => ({
      railOpen,
      setRailOpen,
      prefill,
      setPrefill,
      openAsk,
    }),
    [railOpen, prefill, openAsk],
  )

  return <AskContext.Provider value={value}>{children}</AskContext.Provider>
}

export function useAskContext() {
  const ctx = useContext(AskContext)
  if (!ctx) throw new Error('AskProvider required')
  return ctx
}