/** Runtime Capacitor voice plugin detection — no Capacitor npm imports. */

export function nativeVoicePlugin(env = globalThis) {
  const cap = env.Capacitor
  if (!cap?.isNativePlatform?.()) return null
  const plugin = cap.Plugins?.VoiceRecorder
  if (!plugin?.startRecording || !plugin?.stopRecording) return null
  return plugin
}

export function isNativeVoiceAvailable(env = globalThis) {
  return nativeVoicePlugin(env) != null
}