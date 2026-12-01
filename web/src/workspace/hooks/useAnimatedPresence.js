import { useEffect, useState } from 'react'
import { useReducedMotion } from './useReducedMotion.js'

export function useAnimatedPresence(show) {
  const reduced = useReducedMotion()
  const [present, setPresent] = useState(show)
  const [phase, setPhase] = useState(show ? 'enter' : 'exit')

  useEffect(() => {
    if (reduced) {
      setPresent(show)
      setPhase(show ? 'idle' : 'gone')
      return
    }
    if (show) {
      setPresent(true)
      setPhase('enter')
      const id = requestAnimationFrame(() => setPhase('idle'))
      return () => cancelAnimationFrame(id)
    }
    setPhase('exit')
    const t = setTimeout(() => {
      setPresent(false)
      setPhase('gone')
    }, 180)
    return () => clearTimeout(t)
  }, [show, reduced])

  const className = [
    'ws-presence',
    phase === 'enter' ? 'ws-presence--enter' : '',
    phase === 'exit' ? 'ws-presence--exit' : '',
    reduced ? 'ws-presence--reduced' : '',
  ]
    .filter(Boolean)
    .join(' ')

  return { present, className, reduced }
}