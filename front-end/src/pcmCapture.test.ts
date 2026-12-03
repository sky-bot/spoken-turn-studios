import { afterEach, expect, it, vi } from 'vitest'
import type { CaptureCommand, CaptureMessage } from './pcmCaptureProtocol'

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
