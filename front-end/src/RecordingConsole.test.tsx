import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RecordingConsole } from './RecordingConsole'

class FakeSocket extends EventTarget {
  static readonly CLOSING = 2
  static instances: FakeSocket[] = []
  readonly readyState = 0
  readonly close = vi.fn()

  constructor(readonly url: string) {
    super()
    FakeSocket.instances.push(this)
  }
}

beforeEach(() => {
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe('Recording console', () => {
  it('uses the configured WebSocket endpoint when provided', () => {
    vi.stubEnv('VITE_BACKEND_WS_URL', 'wss://example.test/ws')
    render(<RecordingConsole />)
    expect(FakeSocket.instances[0].url).toBe('wss://example.test/ws')
  })

  it('connects automatically and lets the user reconnect after a drop', () => {
    vi.stubEnv('VITE_BACKEND_WS_URL', '')
    const { unmount } = render(<RecordingConsole />)
    const first = FakeSocket.instances[0]
    expect(first.url).toBe('ws://127.0.0.1:8000/ws')
    expect(screen.getByRole('status').textContent).toBe('Connecting')

    act(() => { first.dispatchEvent(new Event('open')) })
    expect(screen.getByRole('status').textContent).toBe('Connected')
    act(() => { first.dispatchEvent(new Event('close')) })
    expect(screen.getByRole('status').textContent).toBe('Disconnected')

    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(FakeSocket.instances).toHaveLength(2)
    const second = FakeSocket.instances[1]
    act(() => {
      second.dispatchEvent(new Event('error'))
      second.dispatchEvent(new Event('close'))
    })
    expect(screen.getByRole('status').textContent).toBe('Connection failed')
    unmount()
    expect(second.close).toHaveBeenCalledOnce()
  })

  it('shows permission denial and leaves a retry available', async () => {
    const getUserMedia = vi.fn().mockRejectedValue(new DOMException('', 'NotAllowedError'))
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
    vi.stubGlobal('AudioContext', class {})
    render(<RecordingConsole />)
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))

    expect((await screen.findByRole('alert')).textContent).toMatch(/access was denied/i)
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Enable microphone' }).disabled).toBe(false)
  })

  it('shows the microphone signal and releases the device when disabled', async () => {
    const stop = vi.fn()
    const close = vi.fn().mockResolvedValue(undefined)
    const track = Object.assign(new EventTarget(), { stop })
    const getUserMedia = vi.fn().mockResolvedValue({
      getTracks: () => [track],
      getAudioTracks: () => [track],
    })
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
    vi.stubGlobal('requestAnimationFrame', vi.fn().mockReturnValue(1))
    const cancelFrame = vi.fn()
    vi.stubGlobal('cancelAnimationFrame', cancelFrame)
    vi.stubGlobal('AudioContext', class {
      state = 'running'
      close = close
      resume = vi.fn().mockResolvedValue(undefined)
      createMediaStreamSource() { return { connect: vi.fn() } }
      createAnalyser() {
        return {
          fftSize: 1024,
          getFloatTimeDomainData: (samples: Float32Array) => { samples.fill(0.5) },
        }
      }
    })
    render(<RecordingConsole />)
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))

    const disable = await screen.findByRole('button', { name: 'Disable microphone' })
    const meter = screen.getByRole<HTMLMeterElement>('meter', { name: 'Microphone level' })
    expect(getUserMedia).toHaveBeenCalledWith({ audio: true })
    expect(meter.value).toBe(50)
    fireEvent.click(disable)
    expect(meter.value).toBe(0)
    expect(stop).toHaveBeenCalledOnce()
    expect(close).toHaveBeenCalledOnce()
    expect(cancelFrame).toHaveBeenCalledWith(1)
  })
})
