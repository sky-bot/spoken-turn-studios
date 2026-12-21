
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useStreamedSpeech } from './useStreamedSpeech'

function harness() {
  let now = 0
  const scheduled: { at: number; samples: Float32Array; stop: ReturnType<typeof vi.fn> }[] = []
  const context = {
    state: 'running', get currentTime() { return now }, destination: {},
    createBuffer: (_channels: number, count: number, rate: number) => {
      const samples = new Float32Array(count)
      return { duration: count / rate, getChannelData: () => samples }
    },
    createBufferSource: () => {
      const source = {
        buffer: undefined as unknown as AudioBuffer,
        connect: vi.fn(), disconnect: vi.fn(), stop: vi.fn(), onended: undefined,
        start: (at: number) => scheduled.push({ at, samples: source.buffer.getChannelData(0), stop: source.stop }),
      }
      return source
    },
  } as unknown as AudioContext
  const contextRef = { current: context }
  type Props = { chunks: string[]; complete: boolean; turn?: string }
  const hook = renderHook(({ chunks, complete, turn = 'one' }: Props) =>
    useStreamedSpeech(contextRef, turn, chunks, complete, true, false),
    { initialProps: { chunks: [] as string[], complete: false, turn: 'one' } })
  return { ...hook, scheduled, clock: (value: number) => { now = value } }
}

// 40 ms of little-endian PCM. Tests also verify decoding retains sample values.
const chunk = btoa(String.fromCharCode(...Array.from({ length: 960 }, () => [0, 64]).flat()))

afterEach(() => { vi.useRealTimers() })

describe('speech playback reserve', () => {
  it('waits for 160 ms then schedules continuous PCM without changing samples', () => {
    const h = harness()
    h.rerender({ chunks: [chunk], complete: false, turn: 'one' })
    expect(h.scheduled).toHaveLength(0)
    h.clock(0.12)
    h.rerender({ chunks: Array(4).fill(chunk), complete: false, turn: 'one' })
    for (let i = 0; i < 4; i++) expect(h.scheduled[i].at).toBeCloseTo(0.28 + i * 0.04)
    expect(h.scheduled.every(x => x.samples.every(v => v === 0.5))).toBe(true)
    h.clock(0.425) // Only 15 ms remains. Do not add another 40 ms margin.
    h.rerender({ chunks: Array(5).fill(chunk), complete: false, turn: 'one' })
    expect(h.scheduled[4].at).toBeCloseTo(0.44)
  })

  it('bridges a delayed second provider burst without inserting silence', () => {
    const h = harness()
    const arrivals = [0, 0.004, 0.008, 0.012, 0.3, 0.304, 0.308, 0.312]
    for (let i = 0; i < arrivals.length; i++) {
      h.clock(arrivals[i])
      h.rerender({ chunks: Array(i + 1).fill(chunk), complete: false, turn: 'one' })
    }
    expect(h.scheduled).toHaveLength(8)
    for (let i = 1; i < h.scheduled.length; i++) {
      expect(h.scheduled[i].at).toBeCloseTo(h.scheduled[i - 1].at + 0.04)
    }
    expect(h.scheduled[0].at).toBeCloseTo(0.172)
  })

  it('flushes a short final response without waiting for the reserve', () => {
    vi.useFakeTimers()
    const h = harness()
    h.rerender({ chunks: [chunk], complete: true, turn: 'one' })
    expect(h.scheduled).toHaveLength(1)
    expect(h.scheduled[0].at).toBe(0.04)
    act(() => vi.advanceTimersByTime(130))
    expect(h.result.current.playing).toBe(false)
  })

  it('discards buffered speech on interruption and starts a new turn cleanly', () => {
    const h = harness()
    h.rerender({ chunks: [chunk], complete: false, turn: 'one' })
    act(() => h.result.current.stop())
    h.rerender({ chunks: Array(4).fill(chunk), complete: true, turn: 'one' })
    expect(h.scheduled).toHaveLength(0)
    h.rerender({ chunks: [chunk], complete: true, turn: 'two' })
    expect(h.scheduled).toHaveLength(1)
    h.unmount()
    expect(h.scheduled[0].stop).toHaveBeenCalled()
  })

  it('refills after starvation and flushes the final tail', () => {
    const h = harness()
    h.rerender({ chunks: Array(4).fill(chunk), complete: false, turn: 'one' })
    h.clock(1)
    h.rerender({ chunks: Array(5).fill(chunk), complete: false, turn: 'one' })
    expect(h.scheduled).toHaveLength(4)
    h.rerender({ chunks: Array(6).fill(chunk), complete: true, turn: 'one' })
    expect(h.scheduled).toHaveLength(6)
    expect(h.scheduled[4].at).toBe(1.04)
    expect(h.scheduled[5].at).toBe(1.08)
  })
})
