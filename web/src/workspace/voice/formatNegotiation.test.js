import { describe, expect, it } from 'vitest'
import { negotiateRecordingMime, voiceSupported } from './formatNegotiation.js'

describe('formatNegotiation', () => {
  it('prefers opus webm', () => {
    const MR = {
      isTypeSupported: (t) => t === 'audio/webm;codecs=opus',
    }
    expect(negotiateRecordingMime(MR)).toBe('audio/webm;codecs=opus')
  })

  it('voice unsupported without APIs', () => {
    expect(voiceSupported({})).toBe(false)
  })
})