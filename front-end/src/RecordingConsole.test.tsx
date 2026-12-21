import { StrictMode } from 'react'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RecordingConsole as Console } from './RecordingConsole'
import type { CaptureCommand, CaptureMessage, SpeechMessage } from './pcmCaptureProtocol'

const RecordingConsole = () => <Console authorized onAuthRequired={() => {}} />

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
  const readbackSource = { connect: vi.fn(), disconnect: vi.fn(), start: vi.fn(), stop: vi.fn(), onended: null }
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
    currentTime = 0
    destination = {}
    audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) }
    close = close
    resume = vi.fn().mockResolvedValue(undefined)
    decodeAudioData = vi.fn().mockResolvedValue({})
    createBufferSource() { return readbackSource }
    createBuffer(_channels: number, samples: number, rate: number) {
      return { duration: samples / rate, getChannelData: () => new Float32Array(samples) }
    }
    createMediaStreamSource() { return { connect: vi.fn() } }
    createAnalyser() {
      return {
        fftSize: 1024,
        getFloatTimeDomainData: (samples: Float32Array) => { samples.fill(0.5) },
      }
    }
  })
  return { stop, close, getUserMedia, cancelFrame, port, readbackSource }
}

beforeEach(() => {
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.useRealTimers()
})

describe('Recording console', () => {
  it('defaults to GPT-5.4 mini and switches models through the dropdown', () => {
    render(<RecordingConsole />)
    const picker = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Booking model' })
    expect(picker.value).toBe('gpt-5.4-mini')
    expect(new URL(FakeSocket.instances[0].url).searchParams.get('model')).toBe('gpt-5.4-mini')
    fireEvent.change(picker, { target: { value: 'local' } })
    expect(picker.value).toBe('local')
    expect(new URL(FakeSocket.instances.at(-1)!.url).searchParams.get('model')).toBe('local')
  })
  it('uses the configured WebSocket endpoint when provided', () => {
    vi.stubEnv('VITE_BACKEND_WS_URL', 'wss://example.test/ws')
    render(<RecordingConsole />)
    const url = new URL(FakeSocket.instances[0].url)
    expect(url.href.split('?')[0]).toBe('wss://example.test/ws')
    expect(url.searchParams.get('call_id')).toBeTruthy()
  })

  it('connects automatically and lets the user reconnect after a drop', () => {
    vi.stubEnv('VITE_BACKEND_WS_URL', '')
    const { unmount } = render(<RecordingConsole />)
    const first = FakeSocket.instances[0]
    expect(first.url.split('?')[0]).toBe(`ws://${window.location.host}/ws`)
    expect(screen.getByRole('status').textContent).toBe('Connecting')

    act(() => { first.dispatchEvent(new Event('open')) })
    expect(screen.getByRole('status').textContent).toBe('Connected')
    act(() => { first.dispatchEvent(new Event('close')) })
    expect(screen.getByRole('status').textContent).toBe('Disconnected')

    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(FakeSocket.instances).toHaveLength(2)
    const second = FakeSocket.instances[1]
    expect(second.url).toBe(first.url)
    act(() => {
      second.dispatchEvent(new Event('error'))
      second.dispatchEvent(new Event('close'))
    })
    expect(screen.getByRole('status').textContent).toBe('Connection failed')
    unmount()
    expect(second.close).toHaveBeenCalledOnce()
  })

  it('starts fresh on a page load in StrictMode and only resumes on Reconnect', () => {
    const page = () => <StrictMode><RecordingConsole /></StrictMode>
    const readCallId = (socket: FakeSocket) => new URL(socket.url).searchParams.get('call_id')
    const firstMount = render(page())
    expect(FakeSocket.instances).toHaveLength(2)
    const first = FakeSocket.instances[1]
    expect(readCallId(first)).not.toBe(readCallId(FakeSocket.instances[0]))

    act(() => { first.dispatchEvent(new Event('close')) })
    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(readCallId(FakeSocket.instances[2])).toBe(readCallId(first))

    firstMount.unmount()
    render(page())
    expect(FakeSocket.instances).toHaveLength(5)
    expect(readCallId(FakeSocket.instances[4])).not.toBe(readCallId(first))
    expect(readCallId(FakeSocket.instances[4])).not.toBe(readCallId(FakeSocket.instances[3]))
  })

  it('displays the restored draft, recovered reservation, and call trace', () => {
    render(<RecordingConsole />)
    const first = FakeSocket.instances[0]
    act(() => { first.dispatchEvent(new Event('close')) })
    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    const socket = FakeSocket.instances[1]
    act(() => {
      socket.dispatchEvent(new Event('open'))
      for (const reply of [
        { type: 'booking_session', resumed: true },
        { type: 'booking_draft', draft_version: 2, restored: true,
          draft: { date: 'Tomorrow', time: '7 PM', party_size: 4, guest_name: 'Priya' } },
        { type: 'booking_response', draft_version: 2, turn_id: 'yes', status: 'booked', restored: true,
          text: 'You are booked for four.', reservation_id: 'demo-123' },
        { type: 'booking_trace', events: [{ event: 'outcome_recovered', at: '2026-12-07T12:00:00Z', attempt_id: 'attempt-42' }] },
      ]) {
        socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(reply) }))
      }
    })
    expect(screen.getByText('Call resumed.', { exact: false })).toBeTruthy()
    expect(screen.getByText('Priya')).toBeTruthy()
    expect(screen.getByText('demo-123')).toBeTruthy()
    expect(screen.getByText('attempt-42')).toBeTruthy()
  })


  it.each(['played', 'unavailable', 'timed out'] as const)('protects recovered confirmation until audio is %s', async (ending) => {
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
    const { readbackSource } = mockMicrophone()
    const { unmount } = render(<RecordingConsole />)
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const talk = () => screen.getByRole('button', { name: 'Push to talk' }) as HTMLButtonElement
    const first = FakeSocket.instances[0]
    act(() => first.dispatchEvent(new CloseEvent('close', { code: 1012, reason: 'Demo disconnect after booking commit' })))
    expect(screen.getByText('Connection interrupted. Reconnect to recover your booking.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(screen.getByRole('status').textContent).toBe('Reconnecting…')
    expect(talk().disabled).toBe(true)
    const resumed = FakeSocket.instances[1]
    const receive = (msg: object) => resumed.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(msg) }))
    if (ending === 'timed out') vi.useFakeTimers()
    act(() => {
      resumed.readyState = FakeSocket.OPEN
      resumed.dispatchEvent(new Event('open'))
      receive({ type: 'booking_session', resumed: true })
      receive({ type: 'booking_response', draft_version: 2, turn_id: 'yes', status: 'booked',
        restored: true, text: 'You are booked.', reservation_id: 'demo-123' })
    })
    expect(screen.getByRole('status').textContent).toBe('Recovering your booking confirmation…')
    expect(talk().disabled).toBe(true)
    if (ending === 'played') {
      act(() => receive({ type: 'booking_response_audio', draft_version: 2, turn_id: 'yes', mp3_base64: 'SUQz' }))
      await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
      expect(talk().disabled).toBe(true)
      act(() => (readbackSource.onended as (() => void) | null)?.())
    } else if (ending === 'unavailable') {
      act(() => receive({ type: 'booking_response_audio_error', draft_version: 2, turn_id: 'yes' }))
    } else {
      act(() => vi.advanceTimersByTime(15_000))
      vi.useRealTimers()
    }
    expect(screen.getByRole('status').textContent).toBe('Call ended')
    expect(screen.getByRole('button', { name: 'Enable microphone' })).toBeTruthy()
    expect(screen.getByText('You are booked.')).toBeTruthy()
    unmount()
    pause.mockRestore()
  })
  it('autoplays the read-back, stops for push-to-talk and confirms the matching version', async () => {
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
    const { readbackSource } = mockMicrophone()
    render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const reply = (event: object) => act(() => {
      socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) }))
    })

    reply({ type: 'booking_readback', turn_id: 'first', draft_version: 1, text: 'Friday for six. Is that correct?' })
    reply({ type: 'booking_readback_audio', turn_id: 'first', draft_version: 1, mp3_base64: 'SUQz' })
    expect(await screen.findByText('Playing response…')).toBeTruthy()
    expect(readbackSource.start).toHaveBeenCalledOnce()
    expect(screen.getByText('Friday for six. Is that correct?')).toBeTruthy()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Push to talk' }), { key: ' ' })
    expect(readbackSource.stop).toHaveBeenCalledOnce()
    expect(screen.queryByText('Playing response…')).toBeNull()
    reply({ type: 'booking_draft', draft_version: 2 })
    expect(screen.queryByText('Friday for six. Is that correct?')).toBeNull()
    expect(pause).toHaveBeenCalledTimes(2)
    reply({ type: 'booking_readback', turn_id: 'correction', draft_version: 2, text: 'Friday for four. Is that correct?' })
    reply({ type: 'booking_readback_audio', turn_id: 'first', draft_version: 2, mp3_base64: 'SUQz' })
    expect(screen.queryByLabelText('Booking read-back audio')).toBeNull()
    reply({ type: 'booking_readback_audio_error', turn_id: 'correction', draft_version: 2 })
    expect(screen.getByText('Booking read-back audio is unavailable.')).toBeTruthy()
    reply({ type: 'booking_confirmation', turn_id: 'stale-yes', draft_version: 1, status: 'confirmed' })
    expect(screen.queryByText('Booking draft confirmed.')).toBeNull()
    reply({ type: 'booking_confirmation', turn_id: 'yes', draft_version: 2, status: 'confirmed', text: 'Thank you.' })
    expect(screen.getByText('Booking draft confirmed.')).toBeTruthy()
    reply({ type: 'booking_confirmation_audio', turn_id: 'yes', draft_version: 2, mp3_base64: 'SUQz' })
    expect(screen.getByLabelText('Booking confirmation audio')).toBeTruthy()
    act(() => { socket.dispatchEvent(new Event('close')) })
    expect(screen.queryByText('Booking draft confirmed.')).toBeNull()
    pause.mockRestore()
  })

  it('displays the missing-detail question and its audio', () => {
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
    const { unmount } = render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      for (const event of [
        { type: 'booking_question', turn_id: 'first', draft_version: 1, text: 'What time would you like?' },
        { type: 'booking_question_audio', turn_id: 'first', draft_version: 1, mp3_base64: 'SUQz' },
      ]) {
        socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) }))
      }
    })
    expect(screen.getByText('What time would you like?')).toBeTruthy()
    expect(screen.getByLabelText('Booking question audio')).toBeTruthy()
    unmount()
    pause.mockRestore()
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

  it('requests microphone permission on the first push-to-talk click without recording', async () => {
    const { stop, close, getUserMedia, cancelFrame, port } = mockMicrophone()
    render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    const pushToTalk = screen.getByRole<HTMLButtonElement>('button', { name: 'Push to talk' })
    expect(pushToTalk.disabled).toBe(false)
    fireEvent.click(pushToTalk)

    const disable = await screen.findByRole('button', { name: 'Disable microphone' })
    expect(pushToTalk.disabled).toBe(false)
    expect(port.postMessage).not.toHaveBeenCalled()
    const meter = screen.getByRole<HTMLMeterElement>('meter', { name: 'Microphone level' })
    expect(getUserMedia).toHaveBeenCalledWith({ audio: { echoCancellation: true, noiseSuppression: true } })
    expect(meter.value).toBe(50)
    fireEvent.click(disable)
    expect(pushToTalk.disabled).toBe(false)
    expect(meter.value).toBe(0)
    expect(stop).toHaveBeenCalledOnce()
    expect(close).toHaveBeenCalledOnce()
    expect(cancelFrame).toHaveBeenCalledWith(1)
  })

  it('streams the partial tail before ending the turn and plays only the acknowledged WAV', async () => {
    const { port } = mockMicrophone(44_100)
    const createObjectURL = vi.fn<(wav: Blob) => string>()
      .mockReturnValueOnce('blob:first')
      .mockReturnValueOnce('blob:second')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = createObjectURL
      static revokeObjectURL = revokeObjectURL
    })
    const play = vi.fn().mockResolvedValue(undefined)
    const pause = vi.fn()
    const audioSource = vi.fn()
    vi.stubGlobal('Audio', class {
      play = play
      pause = pause
      constructor(url: string) { audioSource(url) }
    })
    const { unmount } = render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const record = screen.getByRole('button', { name: 'Push to talk' })
    const playback = screen.getByRole<HTMLButtonElement>('button', { name: 'Play recording' })
    expect(playback.disabled).toBe(true)
    fireEvent.keyDown(record, { key: ' ' })
    fireEvent.keyDown(record, { key: ' ', repeat: true })

    const start = port.postMessage.mock.calls[0][0] as Extract<CaptureCommand, { type: 'start' }>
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
    function reply(data: string | ArrayBuffer) {
      act(() => { socket.dispatchEvent(new MessageEvent('message', { data })) })
    }
    const wav = new ArrayBuffer(44)
    new Uint8Array(wav).set(new TextEncoder().encode('RIFF\u0024\u0000\u0000\u0000WAVE'))
    reply(wav)
    expect(createObjectURL).not.toHaveBeenCalled()
    reply(JSON.stringify({ type: 'turn_ended', turn_id: turnId, received_bytes: 1768, wav_encode_ms: 21 }))
    expect(playback.disabled).toBe(true)
    reply(wav)
    expect(screen.getByText(`Server received ${(1768).toLocaleString()} audio bytes.`)).toBeTruthy()
    expect(screen.getByText('Transcribing…')).toBeTruthy()
    expect(screen.getByText('Final audio flush')).toBeTruthy()
    expect(screen.getByText('WAV encoding').nextElementSibling?.textContent).toBe('21 ms')
    expect(screen.queryByText(/Release to transcript/)).toBeNull()
    expect(playback.disabled).toBe(false)
    expect(createObjectURL.mock.calls[0][0]).toMatchObject({ size: wav.byteLength, type: 'audio/wav' })
    expect(audioSource).toHaveBeenLastCalledWith('blob:first')
    expect(play).not.toHaveBeenCalled()
    fireEvent.click(playback)
    expect(play).toHaveBeenCalledOnce()
    reply(JSON.stringify({
      type: 'transcript', turn_id: turnId, text: 'Friday at seven.',
      transcription_request_ms: 420, transcription_provider: 'Test recognizer',
    }))
    expect(screen.getByText('Friday at seven.')).toBeTruthy()
    expect(screen.getByText(/Release to transcript/)).toBeTruthy()
    expect(screen.getByText('Transcript UI update')).toBeTruthy()
    expect(screen.getByText('Test recognizer request').nextElementSibling?.textContent).toBe('420 ms')
    expect(screen.getByText('Extracting reservation details…')).toBeTruthy()
    const draft = { date: 'Friday', time: null, party_size: 6, guest_name: 'Priya' }
    reply(JSON.stringify({ type: 'booking_draft', turn_id: turnId, draft, missing_fields: ['time'] }))
    expect(screen.getByRole('region', { name: 'Booking draft' })).toBeTruthy()
    expect(screen.getByText('Date').nextElementSibling?.textContent).toBe('Friday')
    expect(screen.getByText('Time').nextElementSibling?.textContent).toBe('Missing')
    expect(screen.getByText('Party size').nextElementSibling?.textContent).toBe('6')
    expect(screen.getByText('Guest name').nextElementSibling?.textContent).toBe('Priya')

    fireEvent.keyDown(record, { key: ' ' })
    expect(playback.disabled).toBe(true)
    expect(screen.queryByText('Friday at seven.')).toBeNull()
    expect(screen.queryByText('Turn timings')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Booking draft' })).toBeNull()
    expect(pause).toHaveBeenCalled()
    const secondTurn = (port.postMessage.mock.lastCall![0] as Extract<CaptureCommand, { type: 'start' }>).turnId
    fireEvent.keyUp(record, { key: ' ' })
    capture({ type: 'pcm', turnId: secondTurn, bytes: tail })
    capture({ type: 'stopped', turnId: secondTurn })
    reply(JSON.stringify({ type: 'turn_ended', turn_id: secondTurn, received_bytes: tail.byteLength }))
    reply(wav)
    reply(JSON.stringify({ type: 'transcript', turn_id: turnId, text: 'Stale transcript' }))
    expect(screen.getByText('Transcribing…')).toBeTruthy()
    expect(screen.queryByText('Stale transcript')).toBeNull()
    reply(JSON.stringify({ type: 'transcript', turn_id: secondTurn, text: 'Saturday at noon.' }))
    reply(JSON.stringify({ type: 'booking_draft', turn_id: turnId, draft, missing_fields: ['time'] }))
    expect(screen.getByText('Extracting reservation details…')).toBeTruthy()
    expect(screen.queryByText('Priya')).toBeNull()
    reply(JSON.stringify({ type: 'booking_draft_error', turn_id: secondTurn, code: 'booking_extraction_failed' }))
    expect(screen.getByText('The server could not extract reservation details.')).toBeTruthy()
    expect(screen.getByText('Saturday at noon.')).toBeTruthy()
    expect(playback.disabled).toBe(false)
    expect(revokeObjectURL).toHaveBeenCalledExactlyOnceWith('blob:first')
    expect(audioSource).toHaveBeenLastCalledWith('blob:second')
    unmount()
    expect(revokeObjectURL).toHaveBeenLastCalledWith('blob:second')
  })

  it.each([
    { code: 1012, reason: 'Demo disconnect after booking commit', recovery: true },
    { code: 1012, reason: 'Service restart', recovery: false },
  ])('shows the right message when the connection closes after confirmation ($reason)', async ({ code, reason, recovery }) => {
    const { port } = mockMicrophone()
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = () => 'blob:confirmation-test'
      static revokeObjectURL = () => {}
    })
    const { unmount } = render(<RecordingConsole />)
    const socket = FakeSocket.instances[0]
    act(() => {
      socket.readyState = FakeSocket.OPEN
      socket.dispatchEvent(new Event('open'))
    })
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const button = screen.getByRole('button', { name: 'Push to talk' })
    fireEvent.keyDown(button, { key: ' ' })
    const { turnId } = port.postMessage.mock.calls[0][0] as Extract<CaptureCommand, { type: 'start' }>
    fireEvent.keyUp(button, { key: ' ' })
    act(() => {
      port.dispatchEvent(new MessageEvent('message', { data: { type: 'pcm', turnId, bytes: new ArrayBuffer(2) } }))
      port.dispatchEvent(new MessageEvent('message', { data: { type: 'stopped', turnId } }))
      socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({
        type: 'turn_ended', turn_id: turnId, received_bytes: 2,
      }) }))
      socket.dispatchEvent(new MessageEvent('message', { data: new ArrayBuffer(46) }))
      socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({
        type: 'transcript', turn_id: turnId, text: 'Yes',
      }) }))
    })
    expect(screen.getByText('Extracting reservation details…')).toBeTruthy()
    act(() => socket.dispatchEvent(new CloseEvent('close', { code, reason })))

    const reconnectMessage = 'Connection interrupted. Reconnect to recover your booking.'
    const genericMessage = 'The connection closed before the booking draft arrived.'
    expect(screen.getByText(recovery ? reconnectMessage : genericMessage)).toBeTruthy()
    expect(screen.queryByText(recovery ? genericMessage : reconnectMessage)).toBeNull()
    expect(screen.getByRole('button', { name: 'Reconnect' })).toBeTruthy()
    unmount()
    pause.mockRestore()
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
    const { turnId } = port.postMessage.mock.calls[0][0] as Extract<CaptureCommand, { type: 'start' }>
    expect(port.postMessage).toHaveBeenLastCalledWith({ type: 'stop', turnId })
    expect(screen.getByText('Finishing recording…')).toBeTruthy()
  })
})


it.each([true, false])('submits hands-free once and resumes only after the reply (spoken: %s)', async (spoken) => {
  const { port, readbackSource } = mockMicrophone()
  render(<RecordingConsole />)
  const socket = FakeSocket.instances[0]
  socket.readyState = FakeSocket.OPEN
  act(() => socket.dispatchEvent(new Event('open')))
  const toggle = screen.getByRole('switch', { name: 'Hands-free' })
  expect((toggle as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  expect(socket.send).not.toHaveBeenCalled()
  fireEvent.click(toggle)
  expect(screen.getByText('Listening…')).toBeTruthy()
  expect(screen.getByText('Hands-free is on')).toBeTruthy()
  expect(toggle.getAttribute('aria-checked')).toBe('true')
  const listen = port.postMessage.mock.lastCall![0]
  if (listen.type !== 'listen' || listen.listenerId === null) throw new Error('Expected listening command')
  const { listenerId } = listen

  function emit(data: CaptureMessage | SpeechMessage) {
    act(() => port.dispatchEvent(new MessageEvent('message', { data })))
  }
  function reply(data: Record<string, unknown> | ArrayBuffer) {
    act(() => socket.dispatchEvent(new MessageEvent('message', {
      data: data instanceof ArrayBuffer ? data : JSON.stringify(data),
    })))
  }
  const frames = () => socket.send.mock.calls.flatMap(([data]) => typeof data === 'string' ? [JSON.parse(data)] : [])
  emit({ type: 'speech_started', listenerId })
  const start = frames()[0]
  expect(start).toMatchObject({ type: 'turn_start', hands_free: true })
  const turnId = start.turn_id
  emit({ type: 'pcm', turnId, bytes: new ArrayBuffer(2) })
  emit({ type: 'speech_ended', listenerId })
  emit({ type: 'speech_ended', listenerId })
  emit({ type: 'stopped', turnId })
  emit({ type: 'stopped', turnId })
  expect(frames()).toEqual([start, { type: 'turn_end', turn_id: turnId, pcm_bytes: 2 }])
  reply({ type: 'turn_ended', turn_id: turnId, received_bytes: 2 })
  reply(new ArrayBuffer(44))
  reply({ type: 'booking_readback', turn_id: turnId, draft_version: 1, text: 'Is that correct?', audio_pending: spoken })
  expect(screen.queryByText('Listening…')).toBeNull()
  reply({ type: 'turn_processed', turn_id: turnId })
  if (spoken) {
    expect(screen.queryByText('Listening…')).toBeNull()
    reply({ type: 'booking_readback_audio', turn_id: turnId, draft_version: 1, mp3_base64: 'SUQz' })
    await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
    expect(screen.queryByText('Listening…')).toBeNull()
    act(() => (readbackSource.onended as (() => void) | null)?.())
  }
  expect(await screen.findByText('Listening…')).toBeTruthy()
  expect(screen.getByText('Hands-free is on')).toBeTruthy()
  expect(toggle.getAttribute('aria-checked')).toBe('true')
  emit({ type: 'speech_started', listenerId })
  expect(frames()).toHaveLength(2)

  const rearmed = port.postMessage.mock.lastCall![0]
  if (rearmed.type !== 'listen' || rearmed.listenerId === null) throw new Error('Expected listening to resume')
  emit({ type: 'speech_started', listenerId: rearmed.listenerId })
  fireEvent.click(toggle)
  expect(frames().slice(2).map(({ type }) => type)).toEqual(['turn_start', 'turn_cancel'])
  expect(socket.close).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Push to talk' })).toBeTruthy()
})

it('captures a hands-free correction while the read-back is playing', async () => {
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  const { port, readbackSource } = mockMicrophone()
  render(<RecordingConsole />)
  const socket = FakeSocket.instances[0]
  act(() => { socket.readyState = FakeSocket.OPEN; socket.dispatchEvent(new Event('open')) })
  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  fireEvent.click(screen.getByRole('switch', { name: 'Hands-free' }))
  const reply = (event: object) => act(() => socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) })))
  const emit = (data: CaptureMessage | SpeechMessage) => act(() => port.dispatchEvent(new MessageEvent('message', { data })))

  reply({ type: 'booking_readback', turn_id: 'first', draft_version: 1, text: 'For six guests. Is that correct?', audio_pending: true })
  reply({ type: 'booking_readback_audio', turn_id: 'first', draft_version: 1, mp3_base64: 'SUQz' })
  await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
  const listen = port.postMessage.mock.calls.map(([message]) => message).reverse()
    .find((message) => message.type === 'listen' && message.listenerId !== null)
  if (!listen || listen.type !== 'listen' || listen.listenerId === null) throw new Error('Expected read-back listener')
  emit({ type: 'speech_started', listenerId: listen.listenerId })
  expect(readbackSource.stop).toHaveBeenCalledOnce()
  const start = socket.send.mock.calls.map(([data]) => typeof data === 'string' ? JSON.parse(data) : null)
    .find((message) => message?.type === 'turn_start')
  expect(start).toMatchObject({ type: 'turn_start', hands_free: true, interrupted_readback: true })
  emit({ type: 'pcm', turnId: start.turn_id, bytes: new ArrayBuffer(2) })
  emit({ type: 'speech_ended', listenerId: listen.listenerId })
  emit({ type: 'stopped', turnId: start.turn_id })
  expect(socket.send).toHaveBeenCalledWith(JSON.stringify({ type: 'turn_end', turn_id: start.turn_id, pcm_bytes: 2 }))
  expect(screen.queryByText('Playing response…')).toBeNull()
})

it('stops streamed speech when the caller corrects the read-back', async () => {
  const { port, readbackSource } = mockMicrophone()
  render(<RecordingConsole />)
  const socket = FakeSocket.instances[0]
  act(() => { socket.readyState = FakeSocket.OPEN; socket.dispatchEvent(new Event('open')) })
  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  fireEvent.click(screen.getByRole('switch', { name: 'Hands-free' }))
  const reply = (event: object) => act(() => socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) })))
  reply({ type: 'booking_readback', turn_id: 'streamed', draft_version: 1,
    text: 'For six guests. Is that correct?', audio_pending: true })
  reply({ type: 'booking_readback_audio_chunk', turn_id: 'streamed', draft_version: 1,
    pcm_base64: btoa('\0'.repeat(7680)), sample_rate: 24000 })
  await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
  const listen = port.postMessage.mock.calls.map(([message]) => message).reverse()
    .find((message) => message.type === 'listen' && message.listenerId !== null)
  if (!listen || listen.type !== 'listen' || listen.listenerId === null) throw new Error('Expected read-back listener')
  act(() => port.dispatchEvent(new MessageEvent('message', {
    data: { type: 'speech_started', listenerId: listen.listenerId },
  })))
  expect(readbackSource.stop).toHaveBeenCalledOnce()
  const start = socket.send.mock.calls.map(([data]) => typeof data === 'string' ? JSON.parse(data) : null)
    .find((message) => message?.type === 'turn_start')
  expect(start).toMatchObject({ interrupted_readback: true, hands_free: true })
})

it('lets the caller interrupt the lead before the draft arrives', async () => {
  const { port, readbackSource } = mockMicrophone()
  render(<RecordingConsole />)
  const socket = FakeSocket.instances[0]
  act(() => { socket.readyState = FakeSocket.OPEN; socket.dispatchEvent(new Event('open')) })
  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  fireEvent.click(screen.getByRole('switch', { name: 'Hands-free' }))
  const reply = (event: object) => act(() => socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) })))
  reply({ type: 'booking_lead', turn_id: 'streamed', pcm_base64: 'AAA=' })
  await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
  const listen = port.postMessage.mock.calls.map(([message]) => message).reverse()
    .find((message) => message.type === 'listen' && message.listenerId !== null)
  if (!listen || listen.type !== 'listen' || listen.listenerId === null) throw new Error('Expected read-back listener')
  act(() => port.dispatchEvent(new MessageEvent('message', {
    data: { type: 'speech_started', listenerId: listen.listenerId },
  })))
  expect(readbackSource.stop).toHaveBeenCalledOnce()
  const start = socket.send.mock.calls.map(([data]) => typeof data === 'string' ? JSON.parse(data) : null)
    .find((message) => message?.type === 'turn_start')
  expect(start).toMatchObject({ hands_free: true })
})


it.each(['push-to-talk', 'hands-free', 'text only'])('closes after the saved outcome (%s)', async (mode) => {
  const { readbackSource, stop } = mockMicrophone()
  const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  const speak = vi.fn()
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn() })
  render(<RecordingConsole />)
  const socket = FakeSocket.instances[0]
  socket.readyState = FakeSocket.OPEN
  act(() => socket.dispatchEvent(new Event('open')))
  const oldCallId = new URL(socket.url).searchParams.get('call_id')
  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  const toggle = screen.getByRole('switch', { name: 'Hands-free' }) as HTMLButtonElement
  if (mode === 'hands-free') {
    fireEvent.click(toggle)
    expect(screen.getByText('Hands-free is on')).toBeTruthy()
  }

  const receive = (message: object) => act(() => socket.dispatchEvent(new MessageEvent('message', {
    data: JSON.stringify(message),
  })))
  const booked = { turn_id: 'booked', draft_version: 2 }
  const spoken = mode !== 'text only'
  receive({ ...booked, type: 'booking_response', status: 'booked', reservation_id: 'reservation-1',
    text: 'You are booked.', audio_pending: spoken })
  if (spoken) {
    expect(stop).not.toHaveBeenCalled()
    receive({ ...booked, type: 'booking_response_audio', mp3_base64: 'SUQz' })
    await waitFor(() => expect(readbackSource.start).toHaveBeenCalledOnce())
    expect(stop).not.toHaveBeenCalled()
    expect(toggle.disabled).toBe(true)
    if (mode === 'hands-free') {
      expect(screen.getByText('Hands-free is on')).toBeTruthy()
      expect(screen.queryByText('Listening…')).toBeNull()
    }
    expect(socket.send).not.toHaveBeenCalled()
    act(() => (readbackSource.onended as (() => void) | null)?.())
  }
  expect(stop).toHaveBeenCalledOnce()
  expect(socket.close).toHaveBeenCalledOnce()
  expect(screen.getByText('Call ended')).toBeTruthy()
  expect(screen.getByText('reservation-1')).toBeTruthy()
  expect(screen.queryByText('Hands-free is on')).toBeNull()
  expect(toggle.getAttribute('aria-checked')).toBe('false')
  expect(speak).not.toHaveBeenCalled()

  fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
  await screen.findByRole('button', { name: 'Disable microphone' })
  expect(new URL(FakeSocket.instances[1].url).searchParams.get('call_id')).not.toBe(oldCallId)
  expect(screen.queryByText('reservation-1')).toBeNull()
  expect(readbackSource.start).toHaveBeenCalledTimes(spoken ? 1 : 0)
  pause.mockRestore()
})

it('stores a last-word-to-playback sample for the same completed turn', async () => {
  window.history.replaceState(null, '', '/?latency=1')
  const { port } = mockMicrophone(1000)
  const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  render(<RecordingConsole />)
  try {
    const socket = FakeSocket.instances[0]
    expect(new URL(socket.url).searchParams.get('latency_timing')).toBe('1')
    socket.readyState = FakeSocket.OPEN
    act(() => socket.dispatchEvent(new Event('open')))
    fireEvent.click(screen.getByRole('button', { name: 'Enable microphone' }))
    await screen.findByRole('button', { name: 'Disable microphone' })
    const talk = screen.getByRole('button', { name: 'Push to talk' })
    fireEvent.keyDown(talk, { key: ' ' })
    fireEvent.keyUp(talk, { key: ' ' })
    const turnId = JSON.parse(socket.send.mock.calls[0][0] as string).turn_id

    const bytes = new ArrayBuffer(200)
    const wav = new ArrayBuffer(244)
    const data = new DataView(wav)
    data.setUint32(0, 0x52494646)
    data.setUint32(36, 0x64617461)
    data.setUint32(40, 200, true)
    data.setInt16(44, 8000, true)
    const emit = (message: CaptureMessage) => port.dispatchEvent(new MessageEvent('message', { data: message }))
    const reply = (value: object | ArrayBuffer) => socket.dispatchEvent(new MessageEvent('message', {
      data: value instanceof ArrayBuffer ? value : JSON.stringify(value),
    }))
    act(() => {
      emit({ type: 'pcm', turnId, bytes })
      emit({ type: 'stopped', turnId })
      reply({ type: 'turn_ended', turn_id: turnId, received_bytes: 200 })
      reply(wav)
      reply({ type: 'transcript', turn_id: turnId, text: 'Tomorrow', transcription_request_ms: 20 })
      reply({ type: 'booking_question', turn_id: turnId, draft_version: 1, text: 'What time?', extraction_ms: 40 })
      reply({ type: 'booking_question_audio', turn_id: turnId, draft_version: 1, mp3_base64: 'SUQz', synthesis_ms: 60 })
    })
    await waitFor(() => {
      const samples = JSON.parse(sessionStorage.getItem('booking-latency-samples') ?? '[]')
      expect(samples).toHaveLength(1)
      expect(samples[0]).toMatchObject({
        turnId, mode: 'push-to-talk', model: 'gpt-5.4-mini', scenario: 'follow-up', firstAfterRefresh: true,
        transcriptionMs: 20, extractionMs: 40, synthesisMs: 60,
      })
      expect(samples[0].lastWordToPlaybackMs).toBeGreaterThan(0)
    })
  } finally {
    pause.mockRestore()
    window.history.replaceState(null, '', '/')
    sessionStorage.removeItem('booking-latency-samples')
  }
})
