import { describe, expect, it } from 'vitest'
import { RECORDER_CAP_S, initialRecorderState, recorderReducer } from './recorderReducer.js'

describe('recorderReducer', () => {
  it('steps through record and upload', () => {
    let s = initialRecorderState
    s = recorderReducer(s, { type: 'REQUEST_PERMISSION' })
    expect(s.phase).toBe('requesting')
    s = recorderReducer(s, { type: 'PERMISSION_GRANTED', mimeType: 'audio/webm' })
    expect(s.phase).toBe('recording')
    s = recorderReducer(s, { type: 'TICK', elapsedS: 5 })
    expect(s.elapsedS).toBe(5)
    s = recorderReducer(s, { type: 'STOP_REQUEST' })
    expect(s.phase).toBe('stopping')
    s = recorderReducer(s, { type: 'RECORDED', blob: new Blob(), mimeType: 'audio/webm' })
    expect(s.phase).toBe('uploading')
    s = recorderReducer(s, { type: 'UPLOAD_OK' })
    expect(s.phase).toBe('transcribed')
  })

  it('handles cap, denied, unsupported, retry', () => {
    let s = recorderReducer(initialRecorderState, { type: 'CAP_REACHED' })
    expect(s.phase).toBe('stopping')
    s = recorderReducer(initialRecorderState, { type: 'PERMISSION_DENIED' })
    expect(s.errorKey).toMatch(/denied/)
    s = recorderReducer(initialRecorderState, { type: 'UNSUPPORTED' })
    expect(s.errorKey).toMatch(/unsupported/)
    s = recorderReducer(initialRecorderState, {
      type: 'UPLOAD_FAIL',
      pendingRetry: { kind: 'voice' },
    })
    expect(s.pendingRetry).toBeTruthy()
  })

  it('ticks only while recording', () => {
    const idle = recorderReducer(initialRecorderState, { type: 'TICK', elapsedS: 99 })
    expect(idle.elapsedS).toBe(0)
    const rec = recorderReducer(
      { ...initialRecorderState, phase: 'recording' },
      { type: 'TICK', elapsedS: RECORDER_CAP_S },
    )
    expect(rec.elapsedS).toBe(RECORDER_CAP_S)
  })
})