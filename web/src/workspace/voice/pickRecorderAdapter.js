import { createMediaRecorderAdapter } from './mediaRecorderAdapter.js'
import { createNativeRecorderAdapter } from './nativeRecorderAdapter.js'
import { isNativeVoiceAvailable } from './nativeVoiceEnv.js'

export function pickRecorderAdapter(env = globalThis) {
  if (isNativeVoiceAvailable(env)) return createNativeRecorderAdapter(env)
  return createMediaRecorderAdapter()
}