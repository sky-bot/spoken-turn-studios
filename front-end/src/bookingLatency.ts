export type LatencyScenario = 'follow-up' | 'correction' | 'confirmation'

export type LatencySample = {
  turnId: string
  model?: string
  mode: 'push-to-talk' | 'hands-free'
  scenario: LatencyScenario
  endpointMs?: number
  firstAfterRefresh: boolean
  clock: 'output' | 'estimated'
  endOfTurnMs: number
  transcriptionMs?: number
  extractionMs?: number
  reservationWriteMs?: number
  synthesisMs?: number
  leadMs?: number
  gapMs?: number
  firstAudioMs?: number
  browserPlaybackMs: number
  lastWordToPlaybackMs: number
}

export const latencyStorageKey = 'booking-latency-samples'

// The server wraps the microphone PCM in a 44-byte, mono PCM16 WAV header.
export function trailingQuietMs(wav: ArrayBuffer, sampleRate: number): number | undefined {
  if (wav.byteLength < 44 || sampleRate <= 0) return
  const view = new DataView(wav)
  if (view.getUint32(0) !== 0x52494646 || view.getUint32(36) !== 0x64617461) return
  const samples = Math.floor(view.getUint32(40, true) / 2)
  if (44 + samples * 2 > wav.byteLength) return

  const windowSamples = Math.max(1, Math.round(sampleRate / 100))
  function rms(start: number, end: number) {
    let energy = 0
    for (let index = start; index < end; index++) {
      const sample = view.getInt16(44 + index * 2, true) / 32_768
      energy += sample * sample
    }
    return Math.sqrt(energy / (end - start))
  }
  let noiseFloor = Infinity
  for (let start = 0; start < Math.min(samples, windowSamples * 12); start += windowSamples) {
    noiseFloor = Math.min(noiseFloor, rms(start, Math.min(start + windowSamples, samples)))
  }
  const threshold = Math.max(0.012, noiseFloor * 1.6)
  for (let end = samples; end > 0; end -= windowSamples) {
    if (rms(Math.max(0, end - windowSamples), end) >= threshold) return (samples - end) * 1000 / sampleRate
  }
}

export function playbackTimestamp(context: AudioContext, contextStart: number, requestedAt: number) {
  const output = context.getOutputTimestamp?.()
  if (output?.contextTime !== undefined && output.performanceTime &&
      Number.isFinite(output.contextTime) && Number.isFinite(contextStart)) {
    return {
      onsetAt: Math.max(requestedAt, output.performanceTime + (contextStart - output.contextTime) * 1000),
      clock: 'output' as const,
    }
  }
  return {
    onsetAt: requestedAt + ((context.baseLatency || 0) + (context.outputLatency || 0)) * 1000,
    clock: 'estimated' as const,
  }
}

export function saveLatencySample(sample: LatencySample) {
  // Records contain only timing data and remain in this tab across refreshes.
  const existing = JSON.parse(window.sessionStorage.getItem(latencyStorageKey) ?? '[]') as LatencySample[]
  if (existing.some(({ turnId }) => turnId === sample.turnId)) return
  window.sessionStorage.setItem(latencyStorageKey, JSON.stringify([...existing.slice(-499), sample]))
}
