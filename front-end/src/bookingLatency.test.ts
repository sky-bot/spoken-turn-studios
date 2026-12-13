import { expect, it } from 'vitest'
import { playbackTimestamp, trailingQuietMs } from './bookingLatency'

it('estimates the time from the last voiced PCM window to the end of capture', () => {
  const wav = new ArrayBuffer(44 + 800)
  const data = new DataView(wav)
  data.setUint32(0, 0x52494646)
  data.setUint32(36, 0x64617461)
  data.setUint32(40, 800, true)
  expect(trailingQuietMs(wav, 1000)).toBeUndefined()
  for (let sample = 0; sample < 100; sample++) data.setInt16(44 + 2 * sample, 8000, true)

  expect(trailingQuietMs(wav, 1000)).toBe(300)
  for (let sample = 0; sample < 400; sample++) {
    data.setInt16(44 + 2 * sample, sample >= 140 && sample < 200 ? 8000 : 1000, true)
  }
  expect(trailingQuietMs(wav, 1000)).toBe(200)
  expect(trailingQuietMs(wav.slice(0, 300), 1000)).toBeUndefined()
})

it('maps the Web Audio output clock onto the browser performance clock', () => {
  const context = { getOutputTimestamp: () => ({ contextTime: 1, performanceTime: 200 }) } as AudioContext
  expect(playbackTimestamp(context, 1.125, 250)).toEqual({ onsetAt: 325, clock: 'output' })
})

it('uses reported audio latency when the output clock is unavailable', () => {
  const context = { baseLatency: 0.01, outputLatency: 0.02 } as AudioContext
  expect(playbackTimestamp(context, 1, 250)).toEqual({ onsetAt: 280, clock: 'estimated' })
})
