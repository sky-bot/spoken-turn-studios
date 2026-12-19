// @vitest-environment node

import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, expect, it, vi } from 'vitest'
import type { CaptureCommand, CaptureMessage, SpeechMessage } from './pcmCaptureProtocol'

afterEach(() => vi.unstubAllGlobals())

it('encodes complete samples across blocks and flushes the exact silent tail', async () => {
  const messages: CaptureMessage[] = []
  const port = {
    onmessage: (_event: MessageEvent<CaptureCommand>) => {},
    postMessage(message: CaptureMessage, transfer?: ArrayBuffer[]) {
      // Copy as a real MessagePort would and detach the transferred buffer.
      messages.push(structuredClone(message, { transfer }))
    },
  }
  const register = vi.fn()
  vi.stubGlobal('AudioWorkletProcessor', class { port = port })
  vi.stubGlobal('registerProcessor', register)
  await import('./pcmCapture.worklet')
  expect(register).toHaveBeenCalledOnce()
  const [name, Processor] = register.mock.calls[0]
  expect(name).toBe('pcm-capture')
  const processor = new Processor()
  const turnId = 'turn-1'

  processor.process([[Float32Array.of(1)]])
  port.onmessage(new MessageEvent('message', { data: { type: 'start', turnId, chunkSamples: 3 } }))
  processor.process([[Float32Array.of(-1.5, 0)]])
  processor.process([[Float32Array.of(1.5, 0, 0.5)]])
  expect(messages).toEqual([
    { type: 'pcm', turnId, bytes: Uint8Array.of(0, 128, 0, 0, 255, 127).buffer },
  ])

  port.onmessage(new MessageEvent('message', { data: { type: 'stop', turnId } }))
  processor.process([[Float32Array.of(1)]])
  expect(messages.slice(1)).toEqual([
    { type: 'pcm', turnId, bytes: Uint8Array.of(0, 0, 0, 64).buffer },
    { type: 'stopped', turnId },
  ])
})


it('keeps the speech onset and signals one end after trailing silence', async () => {
  vi.resetModules()
  const messages: (CaptureMessage | SpeechMessage)[] = []
  const port = {
    onmessage: (_event: MessageEvent<CaptureCommand>) => {},
    postMessage(message: CaptureMessage | SpeechMessage, transfer?: ArrayBuffer[]) {
      messages.push(structuredClone(message, { transfer }))
    },
  }
  const register = vi.fn()
  vi.stubGlobal('AudioWorkletProcessor', class { port = port })
  vi.stubGlobal('registerProcessor', register)
  vi.stubGlobal('sampleRate', 1000)
  await import('./pcmCapture.worklet')
  const processor = new (register.mock.calls[0][1])()
  function command(data: CaptureCommand) {
    port.onmessage(new MessageEvent('message', { data }))
  }
  function input(milliseconds: number, amplitude: number) {
    for (let elapsed = 0; elapsed < milliseconds; elapsed += 10) {
      processor.process([[new Float32Array(10).fill(amplitude)]])
    }
  }

  command({ type: 'listen', listenerId: 1 })
  input(1000, 0)
  input(20, 0.1)
  input(300, 0)
  expect(messages).toEqual([])
  input(40, 0.25)
  expect(messages).toEqual([{ type: 'speech_started', listenerId: 1 }])
  command({ type: 'start', turnId: 'auto', chunkSamples: 200, handsFree: true })
  const [onset] = messages.slice(1)
  expect(onset?.type).toBe('pcm')
  if (onset?.type !== 'pcm') throw new Error('Expected a pre-roll chunk')
  expect(new Int16Array(onset.bytes).slice(-40).every((sample) => sample === 8192)).toBe(true)
  command({ type: 'endpoint', turnId: 'auto', complete: true })
  input(390, 0)
  input(30, 0.25)
  input(990, 0)
  expect(messages.some(({ type }) => type === 'speech_ended')).toBe(false)
  input(900, 0)
  expect(messages.filter(({ type }) => type === 'speech_ended')).toEqual([{ type: 'speech_ended', listenerId: 1 }])
  command({ type: 'listen', listenerId: 2 })
  input(200, 0)
  input(50, 0.25)
  command({ type: 'start', turnId: 'short', chunkSamples: 200, handsFree: true })
  command({ type: 'endpoint', turnId: 'short', complete: true })
  input(400, 0)
  expect(messages).toContainEqual({ type: 'speech_ended', listenerId: 2 })
})


const fixtureDirectory = resolve('..', 'tests', 'fixtures', 'hands-free')
const handsFreeCases: { file: string; turns: number }[] = JSON.parse(
  readFileSync(resolve(fixtureDirectory, 'cases.json'), 'utf8'),
)

const playbackCases = handsFreeCases.flatMap((fixture) =>
  [16_000, 48_000].flatMap(sampleRate => [false, true].map(predictive => ({ ...fixture, sampleRate, predictive }))),
)

it.each(playbackCases)('detects the expected turns in $file at $sampleRate Hz predictive=$predictive', async ({ file, turns, sampleRate, predictive }) => {
  vi.resetModules()
  const wav = readFileSync(resolve(fixtureDirectory, file))
  const sourceRate = wav.readUInt32LE(24)
  const sampleCount = wav.readUInt32LE(40) / 2
  const sampleAt = (index: number) => wav.readInt16LE(44 + 2 * index) / 32_768
  const samples = Float32Array.from({ length: sampleCount * sampleRate / sourceRate }, (_, index) => {
    const position = index * sourceRate / sampleRate
    const left = Math.floor(position)
    const right = Math.min(left + 1, sampleCount - 1)
    const weight = position - left
    return sampleAt(left) * (1 - weight) + sampleAt(right) * weight
  })
  // The fan is quieter than this marker, so this finds speech after the internal pause.
  let finalSpeech = samples.length - 1
  while (finalSpeech >= 0 && Math.abs(samples[finalSpeech]) <= 0.07) finalSpeech--
  const startedAt: number[] = []
  const endedAt: number[] = []
  const chunks: ArrayBuffer[] = []
  let offset = 0
  let stopped = 0
  const turnId = 'fixture'
  const port = {
    onmessage: (_event: MessageEvent<CaptureCommand>) => {},
    postMessage(message: CaptureMessage | SpeechMessage, transfer?: ArrayBuffer[]) {
      const data = structuredClone(message, { transfer })
      if (data.type === 'speech_started') {
        startedAt.push(offset)
        command({ type: 'start', turnId, chunkSamples: sampleRate / 50, handsFree: true })
      } else if (data.type === 'speech_ended') {
        endedAt.push(offset)
        command({ type: 'stop', turnId })
      } else if (data.type === 'pcm') {
        chunks.push(data.bytes)
      } else if (data.type === 'stopped') {
        stopped++
      }
    },
  }
  function command(data: CaptureCommand) {
    port.onmessage(new MessageEvent('message', { data }))
  }
  const register = vi.fn()
  vi.stubGlobal('AudioWorkletProcessor', class { port = port })
  vi.stubGlobal('registerProcessor', register)
  vi.stubGlobal('sampleRate', sampleRate)
  await import('./pcmCapture.worklet')
  const processor = new (register.mock.calls[0][1])()
  command({ type: 'listen', listenerId: 1, predictive })
  // Simulate the browser starting playback after a silent calibration.
  if (predictive) {
    for (let i = 0; i < sampleRate * 0.3; i += 128) processor.process([[new Float32Array(128)]])
  }

  // Use the same 128-sample blocks that the browser supplies to the worklet.
  for (; offset < samples.length; offset += 128) {
    processor.process([[samples.subarray(offset, offset + 128)]])
  }
  expect(startedAt).toHaveLength(turns)
  expect(endedAt).toHaveLength(turns)
  expect(stopped).toBe(turns)
  if (turns === 0) {
    expect(chunks).toHaveLength(0)
  } else {
    const firstSpeech = samples.findIndex((sample) => Math.abs(sample) > 0.07)
    expect(startedAt[0]).toBeLessThan(firstSpeech + sampleRate / 5)
    expect(endedAt[0]).toBeGreaterThan(finalSpeech + sampleRate * 0.85)
    expect(chunks.reduce((total, chunk) => total + chunk.byteLength, 0)).toBeGreaterThan(
      (finalSpeech - firstSpeech) * 2,
    )
  }
})
