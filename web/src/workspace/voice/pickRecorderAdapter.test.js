import { describe, expect, it, vi } from 'vitest'
import { pickRecorderAdapter } from './pickRecorderAdapter.js'

describe('pickRecorderAdapter', () => {
  it('prefers native when Capacitor voice plugin is present', () => {
    const env = {
      Capacitor: {
        isNativePlatform: () => true,
        Plugins: {
          VoiceRecorder: {
            startRecording: vi.fn(),
            stopRecording: vi.fn(),
          },
        },
      },
    }
    const adapter = pickRecorderAdapter(env)
    expect(adapter.createAnalyser()).toBeNull()
    expect(adapter.stopStream).not.toThrow()
  })

  it('falls back to MediaRecorder adapter on web', () => {
    const env = {
      navigator: { mediaDevices: { getUserMedia: vi.fn() } },
      MediaRecorder: class {
        static isTypeSupported() {
          return true
        }
      },
    }
    const adapter = pickRecorderAdapter(env)
    expect(adapter.requestStream).toBeTypeOf('function')
  })
})