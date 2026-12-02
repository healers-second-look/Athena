import { describe, expect, it, vi } from 'vitest'
import { createNativeRecorderAdapter } from './nativeRecorderAdapter.js'

describe('createNativeRecorderAdapter', () => {
  it('stop returns blob from plugin base64 payload', async () => {
    const stopRecording = vi.fn().mockResolvedValue({
      value: { recordDataBase64: 'YWE=', mimeType: 'audio/aac' },
    })
    const env = {
      Capacitor: {
        isNativePlatform: () => true,
        Plugins: {
          VoiceRecorder: {
            startRecording: vi.fn(),
            stopRecording,
            requestAudioRecordingPermission: vi.fn().mockResolvedValue({ value: true }),
          },
        },
      },
    }
    const adapter = createNativeRecorderAdapter(env)
    const stream = await adapter.requestStream()
    const { start, stop } = adapter.createRecorder(stream, 'audio/aac')
    start()
    const blob = await stop()
    expect(blob.type).toBe('audio/aac')
    expect(blob.size).toBe(2)
  })
})