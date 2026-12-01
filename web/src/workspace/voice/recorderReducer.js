/** Pure recorder state machine for hold-to-talk and tap-to-toggle. */

export const RECORDER_CAP_S = 120
export const RECORDER_WARN_S = 15

export const initialRecorderState = {
  phase: 'idle',
  holdMode: false,
  elapsedS: 0,
  errorKey: null,
  errorDetail: null,
  blob: null,
  mimeType: null,
  pendingRetry: null,
}

export function recorderReducer(state, action) {
  switch (action.type) {
    case 'RESET':
      return { ...initialRecorderState, holdMode: state.holdMode }
    case 'SET_HOLD_MODE':
      return { ...state, holdMode: Boolean(action.holdMode) }
    case 'REQUEST_PERMISSION':
      return { ...state, phase: 'requesting', errorKey: null, errorDetail: null }
    case 'PERMISSION_GRANTED':
      return { ...state, phase: 'recording', elapsedS: 0, blob: null, mimeType: action.mimeType }
    case 'PERMISSION_DENIED':
      return { ...state, phase: 'error', errorKey: 'correction.mic.denied', errorDetail: null }
    case 'UNSUPPORTED':
      return { ...state, phase: 'error', errorKey: 'correction.mic.unsupported', errorDetail: null }
    case 'NO_MIC':
      return { ...state, phase: 'error', errorKey: 'correction.mic.none', errorDetail: null }
    case 'TICK':
      if (state.phase !== 'recording') return state
      return { ...state, elapsedS: action.elapsedS }
    case 'CAP_REACHED':
      return { ...state, phase: 'stopping' }
    case 'STOP_REQUEST':
      if (state.phase !== 'recording') return state
      return { ...state, phase: 'stopping' }
    case 'RECORDED':
      return {
        ...state,
        phase: 'uploading',
        blob: action.blob,
        mimeType: action.mimeType || state.mimeType,
      }
    case 'UPLOAD_OK':
      return { ...state, phase: 'transcribed', pendingRetry: null }
    case 'UPLOAD_FAIL':
      return {
        ...state,
        phase: 'error',
        errorKey: 'correction.network.retry',
        pendingRetry: action.pendingRetry,
      }
    case 'DISCARD':
      return { ...initialRecorderState, holdMode: state.holdMode }
    default:
      return state
  }
}

export function secondsRemaining(elapsedS) {
  return Math.max(0, RECORDER_CAP_S - elapsedS)
}

export function showCountdown(elapsedS) {
  return secondsRemaining(elapsedS) <= RECORDER_WARN_S && elapsedS > 0
}