import { useCallback, useEffect, useRef } from 'react'

const DELAY_MS = 5000

export function useDelayedCommit({ onCommit, onUndo, onFail }) {
  const pending = useRef(null)
  const timer = useRef(null)

  const flush = useCallback(
    async ({ navigateAway = false } = {}) => {
      if (!pending.current) return
      const job = pending.current
      pending.current = null
      clearTimeout(timer.current)
      try {
        await onCommit(job)
      } catch (err) {
        onFail?.(job, err)
      }
      if (navigateAway) {
        /* noop marker */
      }
    },
    [onCommit, onFail],
  )

  const schedule = useCallback(
    (job, toast) => {
      if (pending.current) flush()
      pending.current = job
      clearTimeout(timer.current)
      timer.current = setTimeout(() => flush(), DELAY_MS)
      toast?.({
        message: job.toastMessage,
        undo: () => {
          pending.current = null
          clearTimeout(timer.current)
          onUndo?.(job)
        },
      })
    },
    [flush, onUndo],
  )

  useEffect(() => {
    const onHide = () => flush()
    window.addEventListener('pagehide', onHide)
    return () => {
      window.removeEventListener('pagehide', onHide)
      flush()
    }
  }, [flush])

  return { schedule, flush }
}