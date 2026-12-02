import { base64ToBlob } from './base64ToBlob.js'
import { nativeVoicePlugin } from './nativeVoiceEnv.js'

/** Capacitor VoiceRecorder bridge — plugin accessed only at runtime via window. */

export function createNativeRecorderAdapter(env = globalThis) {
  const plugin = () => {
    const p = nativeVoicePlugin(env)
    if (!p) throw new Error('native_voice_unavailable')
    return p
  }

  return {
    async requestStream() {
      const p = plugin()
      if (p.requestAudioRecordingPermission) {
        const perm = await p.requestAudioRecordingPermission()
        if (perm?.value !== true) {
          const err = new Error('permission_denied')
          err.name = 'NotAllowedError'
          throw err
        }
      }
      return { __native: true }
    },

    createAnalyser() {
      return null
    },

    createRecorder(_stream, mimeType) {
      const typeHint = mimeType || 'audio/aac'
      return {
        recorder: null,
        start: () => plugin().startRecording(),
        stop: async () => {
          const result = await plugin().stopRecording()
          const payload = result?.value ?? result
          const b64 = payload?.recordDataBase64
          if (!b64) throw new Error('native_voice_empty')
          const mime = payload?.mimeType || typeHint
          return base64ToBlob(b64, mime)
        },
      }
    },

    stopStream() {},
  }
}