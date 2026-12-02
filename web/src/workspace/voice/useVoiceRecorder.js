import { useCallback, useEffect, useReducer, useRef } from 'react'
import {
  negotiateRecordingMimeForEnv,
  voiceSupported,
} from './formatNegotiation.js'
import { pickRecorderAdapter } from './pickRecorderAdapter.js'
import {
  RECORDER_CAP_S,
  initialRecorderState,
  recorderReducer,
  showCountdown,
} from './recorderReducer.js'

export function useVoiceRecorder({ onBlobReady, adapter: adapterIn } = {}) {
  const [state, dispatch] = useReducer(recorderReducer, initialRecorderState)
  const adapter = useRef(adapterIn || pickRecorderAdapter()).current
  const streamRef = useRef(null)
  const recorderRef = useRef(null)
  const analyserRef = useRef(null)
  const tickRef = useRef(null)
  const startedRef = useRef(0)
  const levelRef = useRef(0)

  const cleanupStream = useCallback(() => {
    if (streamRef.current) {
      adapter.stopStream(streamRef.current)
      streamRef.current = null
    }
    if (analyserRef.current?.ctx) {
      analyserRef.current.ctx.close().catch(() => {})
      analyserRef.current = null
    }
    recorderRef.current = null
    if (tickRef.current) {
      clearInterval(tickRef.current)
      tickRef.current = null
    }
  }, [adapter])

  const beginRecording = useCallback(async () => {
    if (!voiceSupported()) {
      dispatch({ type: 'UNSUPPORTED' })
      return
    }
    const mimeType = negotiateRecordingMimeForEnv()
    if (!mimeType) {
      dispatch({ type: 'UNSUPPORTED' })
      return
    }
    dispatch({ type: 'REQUEST_PERMISSION' })
    try {
      const stream = await adapter.requestStream({ audio: true })
      streamRef.current = stream
      analyserRef.current = adapter.createAnalyser(stream)
      const { recorder, start, stop } = adapter.createRecorder(stream, mimeType)
      recorderRef.current = { stop }
      startedRef.current = Date.now()
      start()
      dispatch({ type: 'PERMISSION_GRANTED', mimeType })
      tickRef.current = setInterval(() => {
        const elapsedS = Math.floor((Date.now() - startedRef.current) / 1000)
        dispatch({ type: 'TICK', elapsedS })
        if (elapsedS >= RECORDER_CAP_S) {
          dispatch({ type: 'CAP_REACHED' })
        }
      }, 250)
    } catch (err) {
      cleanupStream()
      const name = err?.name || ''
      if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
        dispatch({ type: 'NO_MIC' })
      } else {
        dispatch({ type: 'PERMISSION_DENIED' })
      }
    }
  }, [adapter, cleanupStream])

  const finishRecording = useCallback(async () => {
    if (tickRef.current) {
      clearInterval(tickRef.current)
      tickRef.current = null
    }
    const wrap = recorderRef.current
    if (!wrap) return
    try {
      const blob = await wrap.stop()
      dispatch({ type: 'RECORDED', blob, mimeType: blob.type })
      cleanupStream()
      onBlobReady?.({ blob, mimeType: blob.type })
    } catch {
      dispatch({ type: 'UPLOAD_FAIL', pendingRetry: 'voice' })
      cleanupStream()
    }
  }, [cleanupStream, onBlobReady])

  useEffect(() => {
    if (state.phase === 'stopping') finishRecording()
  }, [state.phase, finishRecording])

  useEffect(() => {
    if (state.phase === 'recording' && state.elapsedS >= RECORDER_CAP_S) {
      dispatch({ type: 'STOP_REQUEST' })
    }
  }, [state.elapsedS, state.phase])

  useEffect(() => () => cleanupStream(), [cleanupStream])

  const sampleLevel = useCallback(() => {
    const an = analyserRef.current?.analyser
    if (!an) return 0
    const data = new Uint8Array(an.frequencyBinCount)
    an.getByteFrequencyData(data)
    let sum = 0
    for (const v of data) sum += v
    const avg = sum / (data.length * 255)
    levelRef.current = avg
    return avg
  }, [])

  return {
    state,
    dispatch,
    beginRecording,
    finishRecording,
    sampleLevel,
    showCountdown: showCountdown(state.elapsedS),
    supported: voiceSupported(),
  }
}