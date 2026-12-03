import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RecordingConsole } from './RecordingConsole'
import type { CaptureCommand, CaptureMessage } from './pcmCaptureProtocol'

class FakeSocket extends EventTarget {
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static instances: FakeSocket[] = []
  readyState = 0
  bufferedAmount = 0
  readonly close = vi.fn()
  readonly send = vi.fn<(data: string | ArrayBuffer) => void>()

  constructor(readonly url: string) {
    super()
    FakeSocket.instances.push(this)
  }
}

function mockMicrophone(sampleRate = 48_000) {
  const stop = vi.fn()
  const close = vi.fn().mockResolvedValue(undefined)
  const track = Object.assign(new EventTarget(), { stop })
  const getUserMedia = vi.fn().mockResolvedValue({
    getTracks: () => [track],
    getAudioTracks: () => [track],
  })
  const port = Object.assign(new EventTarget(), {
    postMessage: vi.fn<(command: CaptureCommand) => void>(),
    start: vi.fn(),
    close: vi.fn(),
  })
  vi.stubGlobal('AudioWorkletNode', class {
    port = port
    connect = vi.fn()
    disconnect = vi.fn()
  })
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
  vi.stubGlobal('requestAnimationFrame', vi.fn().mockReturnValue(1))
  const cancelFrame = vi.fn()
  vi.stubGlobal('cancelAnimationFrame', cancelFrame)
  vi.stubGlobal('AudioContext', class {
    state = 'running'
    sampleRate = sampleRate
    audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) }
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
  return { stop, close, getUserMedia, cancelFrame, port }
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
    const { stop, close, getUserMedia, cancelFrame } = mockMicrophone()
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

  it('streams full chunks and the partial tail before ending the turn', async () => {
    const { port } = mockMicrophone(44_100)
    render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const record = screen.getByRole('button', { name: 'Push to talk' })
    fireEvent.keyDown(record, { key: ' ' })
    fireEvent.keyDown(record, { key: ' ', repeat: true })

    const start = port.postMessage.mock.calls[0][0]
    const { turnId } = start
    const full = new ArrayBuffer(1764)
    const tail = new Uint8Array([0, 0, 12, 34]).buffer
    expect(port.postMessage).toHaveBeenCalledExactlyOnceWith({ type: 'start', turnId, chunkSamples: 882 })
    expect(JSON.parse(String(socket.send.mock.calls[0][0]))).toEqual({
      type: 'turn_start', turn_id: turnId, sample_rate: 44_100, channels: 1, format: 'pcm_s16le',
    })
    function capture(data: CaptureMessage) {
      act(() => { port.dispatchEvent(new MessageEvent('message', { data })) })
    }
    capture({ type: 'pcm', turnId, bytes: full })
    fireEvent.keyUp(record, { key: ' ' })
    expect(port.postMessage).toHaveBeenLastCalledWith({ type: 'stop', turnId })
    expect(socket.send.mock.calls.slice(1)).toEqual([[full]])
    capture({ type: 'pcm', turnId, bytes: tail })
    capture({ type: 'stopped', turnId })
    expect(socket.send.mock.calls.slice(1, 3)).toEqual([[full], [tail]])
    expect(JSON.parse(String(socket.send.mock.calls[3][0]))).toEqual({
      type: 'turn_end', turn_id: turnId, pcm_bytes: 1768,
    })
    act(() => {
      socket.dispatchEvent(new MessageEvent('message', {
        data: JSON.stringify({ type: 'turn_ended', turn_id: turnId, received_bytes: 1768 }),
      }))
    })
    expect(screen.getByText(`Server received ${(1768).toLocaleString()} audio bytes.`)).toBeTruthy()
  })

  it('uses pointer capture so release can finish a turn outside the button', async () => {
    const { port } = mockMicrophone()
    render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const setPointerCapture = vi.fn()
    const record = Object.assign(screen.getByRole('button', { name: 'Push to talk' }), {
      setPointerCapture,
      hasPointerCapture: (pointerId: number) => pointerId === 1,
    })
    fireEvent.pointerDown(record, { button: 0, pointerId: 1, isPrimary: true })
    expect(setPointerCapture).toHaveBeenCalledWith(1)
    fireEvent.pointerUp(record, { button: 0, pointerId: 1, clientX: 1000 })
    const { turnId } = port.postMessage.mock.calls[0][0]
    expect(port.postMessage).toHaveBeenLastCalledWith({ type: 'stop', turnId })
    expect(screen.getByText('Finishing recording…')).toBeTruthy()
  })
})
