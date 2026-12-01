/** Prefer opus webm/ogg, then mp4 for Safari. */

const CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
  'audio/aac',
]

export function negotiateRecordingMime(MediaRecorderCtor = globalThis.MediaRecorder) {
  if (!MediaRecorderCtor) return null
  if (typeof MediaRecorderCtor.isTypeSupported !== 'function') return 'audio/webm'
  for (const type of CANDIDATES) {
    if (MediaRecorderCtor.isTypeSupported(type)) return type
  }
  return null
}

export function voiceSupported(env = globalThis) {
  return Boolean(
    env.navigator?.mediaDevices?.getUserMedia &&
      env.MediaRecorder &&
      negotiateRecordingMime(env.MediaRecorder),
  )
}