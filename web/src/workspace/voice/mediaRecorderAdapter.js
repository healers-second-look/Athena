/** Thin MediaRecorder wrapper — injectable for tests. */

export function createMediaRecorderAdapter({
  getUserMedia,
  MediaRecorder: MR,
  AudioContext: AC,
} = {}) {
  const gum = getUserMedia || navigator.mediaDevices?.getUserMedia?.bind(navigator.mediaDevices)
  const Recorder = MR || globalThis.MediaRecorder
  const AudioCtx = AC || globalThis.AudioContext || globalThis.webkitAudioContext

  return {
  async requestStream(constraints = { audio: true }) {
      if (!gum) throw new Error('no_get_user_media')
      return gum(constraints)
    },

    createAnalyser(stream) {
      if (!AudioCtx) return null
      const ctx = new AudioCtx()
      const src = ctx.createMediaStreamSource(stream)
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 256
      src.connect(analyser)
      return { ctx, analyser }
    },

    createRecorder(stream, mimeType) {
      const chunks = []
      const recorder = new Recorder(stream, mimeType ? { mimeType } : undefined)
      recorder.addEventListener('dataavailable', (e) => {
        if (e.data?.size) chunks.push(e.data)
      })
      return {
        recorder,
        start: () => recorder.start(250),
        stop: () =>
          new Promise((resolve) => {
            recorder.addEventListener(
              'stop',
              () => {
                const type = mimeType || recorder.mimeType || 'audio/webm'
                resolve(new Blob(chunks, { type }))
              },
              { once: true },
            )
            recorder.stop()
          }),
      }
    },

    stopStream(stream) {
      for (const track of stream.getTracks()) track.stop()
    },
  }
}