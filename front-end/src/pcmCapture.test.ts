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
  input(400, 0)
  input(30, 0.25)
  input(790, 0)
  expect(messages.some(({ type }) => type === 'speech_ended')).toBe(false)
  input(900, 0)
  expect(messages.filter(({ type }) => type === 'speech_ended')).toEqual([{ type: 'speech_ended', listenerId: 1 }])
})
