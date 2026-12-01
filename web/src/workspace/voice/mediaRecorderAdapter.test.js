import { describe, expect, it, vi } from 'vitest'
import { createMediaRecorderAdapter } from './mediaRecorderAdapter.js'

describe('mediaRecorderAdapter', () => {
  it('records chunks and stops tracks', async () => {
    const stop = vi.fn()
    const stream = { getTracks: () => [{ stop }] }
    const listeners = new Map()
    class FakeRecorder {
      constructor(_stream, opts) {
        this.mimeType = opts?.mimeType || 'audio/webm'
      }
      addEventListener(type, fn) {
        listeners.set(type, fn)
      }
      start() {}
      stop() {
        listeners.get('dataavailable')?.({ data: new Blob(['a'], { type: 'audio/webm' }) })
        listeners.get('stop')?.()
      }
    }
    const adapter = createMediaRecorderAdapter({
      getUserMedia: async () => stream,
      MediaRecorder: FakeRecorder,
      AudioContext: undefined,
    })
    const got = await adapter.requestStream()
    const rec = adapter.createRecorder(got, 'audio/webm')
    rec.start()
    const blob = await rec.stop()
    expect(blob.size).toBeGreaterThan(0)
    adapter.stopStream(stream)
    expect(stop).toHaveBeenCalled()
  })
})