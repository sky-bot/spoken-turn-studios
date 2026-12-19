import { useEffect, useRef, useState, type RefObject } from 'react'
import { trailingQuietMs } from './bookingLatency'
import { isBookingDemoDisconnect } from './bookingDisconnect'
import { readBookingDraft, type BookingDraftState } from './bookingDraft'
import type { CaptureCommand, CaptureMessage, PcmCapture } from './pcmCaptureProtocol'

type RecordingState =
  | { phase: 'idle' | 'recording' | 'finishing' }
  | { phase: 'awaiting-wav'; bytes: number }
  | { phase: 'received'; bytes: number }
  | { phase: 'error'; message: string }

type TranscriptState =
  | { phase: 'pending' }
  | { phase: 'received'; text: string }
  | { phase: 'error'; message: string }

export type TurnTiming = {
  benchmark?: {
    turnId: string
    mode: 'push-to-talk' | 'hands-free'
    endpointMs?: number
    firstAfterRefresh: boolean
    lastVoiceAt?: number
  }
  heldMs: number
  flushMs: number
  acknowledgementMs: number
  wavDeliveryMs: number
  wavReceivedAt: number
  releasedAt: number
  startedAt: number
  wavEncodeMs?: number
  transcriptReceivedAt?: number
  transcriptionRequestMs?: number
  transcriptionProvider?: string
  transcriptSucceeded?: boolean
}

const chunkMilliseconds = 20
const finishTimeoutMilliseconds = 5000
const transcriptTimeoutMilliseconds = 27000
// An earlier turn can still be transcribing (25 s) and extracting (30 s).
const draftTimeoutMilliseconds = 57000
const processingTimeoutMilliseconds = 65_000
const maxQueuedAudioBytes = 512 * 1024

function readReply(data: unknown) {
  if (typeof data !== 'string') return null
  try {
    return JSON.parse(data)
  } catch {
    return null
  }
}

function readDuration(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined
}

export function useRecording(
  socketRef: RefObject<WebSocket | null>,
  captureRef: RefObject<PcmCapture | null>,
  microphoneActive: boolean,
  measureLatency = false,
) {
  const [state, setState] = useState<RecordingState>({ phase: 'idle' })
  const [wav, setWav] = useState<Blob | null>(null)
  const [transcript, setTranscript] = useState<TranscriptState | null>(null)
  const [bookingDraft, setBookingDraft] = useState<BookingDraftState | null>(null)
  const [timing, setTiming] = useState<TurnTiming | null>(null)
  const [processing, setProcessing] = useState(false)
  const cancelProcessing = useRef<(() => void) | null>(null)
  const pageTurns = useRef(0)
  const cancelResults = useRef<(() => void) | null>(null)
  const active = useRef<{ stop: () => void; dispose: () => void; onMicrophoneStopped: () => void; cancelHandsFree: () => void } | null>(null)

  useEffect(() => () => {
    active.current?.dispose()
    cancelResults.current?.()
    cancelProcessing.current?.()
  }, [])
  useEffect(() => {
    if (!microphoneActive) active.current?.onMicrophoneStopped()
  }, [microphoneActive])

  function waitForResults(socket: WebSocket, turnId: string, audioTiming: TurnTiming) {
    setTranscript({ phase: 'pending' })
    let awaitingDraft = false
    let deadline = window.setTimeout(() => {
      finishTranscript({ phase: 'error', message: 'No transcript arrived from the server.' })
    }, transcriptTimeoutMilliseconds)

    function cleanup() {
      window.clearTimeout(deadline)
      socket.removeEventListener('message', onMessage)
      socket.removeEventListener('close', onDisconnect)
      socket.removeEventListener('error', onDisconnect)
      cancelResults.current = null
    }

    function finishTranscript(result: TranscriptState) {
      cleanup()
      setTranscript(result)
    }

    function finishDraft(result: BookingDraftState) {
      cleanup()
      setBookingDraft(result)
    }

    function onDisconnect(event: Event) {
      if (isBookingDemoDisconnect(event)) {
        cleanup()
        setBookingDraft(null)
        return
      }
      if (awaitingDraft) {
        finishDraft({ phase: 'error', message: 'The connection closed before the booking draft arrived.' })
      } else {
        finishTranscript({ phase: 'error', message: 'The connection closed before the transcript arrived.' })
      }
    }

    function onMessage({ data }: MessageEvent) {
      const receivedAt = performance.now()
      const reply = readReply(data)
      if (reply?.turn_id !== turnId) return
      if (awaitingDraft) {
        if (reply.type === 'booking_draft') {
          const draft = readBookingDraft(reply.draft)
          finishDraft(draft
            ? { phase: 'received', draft }
            : { phase: 'error', message: 'The server returned an invalid booking draft.' })
        } else if (reply.type === 'booking_draft_error') {
          finishDraft({ phase: 'error', message: 'The server could not extract reservation details.' })
        }
        return
      }

      const succeeded = reply.type === 'transcript' && typeof reply.text === 'string'
      if (!succeeded && reply.type !== 'transcription_error') return
      setTiming({
        ...audioTiming,
        transcriptReceivedAt: receivedAt,
        transcriptionRequestMs: readDuration(reply.transcription_request_ms),
        transcriptionProvider: typeof reply.transcription_provider === 'string' ? reply.transcription_provider : undefined,
        transcriptSucceeded: succeeded,
      })
      if (succeeded) {
        const text = reply.text.trim()
        if (!text) {
          finishTranscript({ phase: 'received', text })
          return
        }
        setTranscript({ phase: 'received', text })
        setBookingDraft({ phase: 'pending' })
        awaitingDraft = true
        window.clearTimeout(deadline)
        deadline = window.setTimeout(() => {
          finishDraft({ phase: 'error', message: 'No booking draft arrived from the server.' })
        }, draftTimeoutMilliseconds)
      } else if (reply.type === 'transcription_error') {
        finishTranscript({ phase: 'error', message: 'The server could not transcribe this recording.' })
      }
    }

    cancelResults.current = cleanup
    socket.addEventListener('message', onMessage)
    socket.addEventListener('close', onDisconnect)
    socket.addEventListener('error', onDisconnect)
  }

  function waitForProcessing(socket: WebSocket, turnId: string) {
    setProcessing(true)
    const timeout = window.setTimeout(() => {
      finish()
      setState({ phase: 'error', message: 'The agent took too long to respond. Please repeat that turn.' })
    }, processingTimeoutMilliseconds)
    function finish() {
      window.clearTimeout(timeout)
      socket.removeEventListener('message', onMessage)
      socket.removeEventListener('close', finish)
      socket.removeEventListener('error', finish)
      cancelProcessing.current = null
      setProcessing(false)
    }
    function onMessage({ data }: MessageEvent) {
      const reply = readReply(data)
      if (reply?.type === 'turn_processed' && reply.turn_id === turnId) finish()
    }
    cancelProcessing.current = finish
    socket.addEventListener('message', onMessage)
    socket.addEventListener('close', finish)
    socket.addEventListener('error', finish)
  }

  function start(handsFree = false, interruptedReadback = false) {
    const connection = socketRef.current
    const capture = captureRef.current
    if (active.current || !capture || connection?.readyState !== WebSocket.OPEN) return false

    cancelResults.current?.()
    cancelProcessing.current?.()
    setTranscript(null)
    setBookingDraft(null)
    setTiming(null)
    const socket = connection
    const { port, sampleRate } = capture
    const turnId = crypto.randomUUID()
    const startedAt = performance.now()
    let endpointMs: number | undefined
    const firstAfterRefresh = pageTurns.current === 0
    let releasedAt = startedAt
    let endSentAt = startedAt
    let acknowledgedAt = startedAt
    let wavEncodeMs: number | undefined
    let pcmBytes = 0
    let stopping = false
    let endSent = false
    let awaitingWav = false
    let timeout: number | undefined

    function dispose() {
      window.clearTimeout(timeout)
      window.removeEventListener('blur', stop)
      socket.removeEventListener('close', onDisconnect)
      socket.removeEventListener('error', onDisconnect)
      socket.removeEventListener('message', onReply)
      port.removeEventListener('message', onCapture)
      active.current = null
    }

    function fail(message: string) {
      dispose()
      cancelProcessing.current?.()
      port.postMessage({ type: 'stop', turnId } satisfies CaptureCommand)
      // Closing an interrupted connection discards its unfinished server turn.
      if (socket.readyState === WebSocket.OPEN) socket.close()
      setState({ phase: 'error', message })
    }

    function onDisconnect() {
      fail('The connection dropped before the turn finished. Reconnect and repeat that turn.')
    }

    function onReply({ data }: MessageEvent) {
      const receivedAt = performance.now()
      if (data instanceof ArrayBuffer) {
        if (!awaitingWav) return
        const quietMs = measureLatency ? trailingQuietMs(data, sampleRate) : undefined
        const audioTiming: TurnTiming = {
          ...(measureLatency && {
            benchmark: {
              turnId, endpointMs, mode: handsFree ? 'hands-free' as const : 'push-to-talk' as const, firstAfterRefresh,
              lastVoiceAt: quietMs === undefined ? undefined : releasedAt - quietMs,
            },
          }),
          startedAt,
          releasedAt,
          heldMs: releasedAt - startedAt,
          flushMs: endSentAt - releasedAt,
          acknowledgementMs: acknowledgedAt - endSentAt,
          wavDeliveryMs: receivedAt - acknowledgedAt,
          wavReceivedAt: receivedAt,
          wavEncodeMs,
        }
        dispose()
        setWav(new Blob([data], { type: 'audio/wav' }))
        setState({ phase: 'received', bytes: pcmBytes })
        setTiming(audioTiming)
        waitForResults(socket, turnId, audioTiming)
        return
      }
      const reply = readReply(data)
      const adaptive = new URLSearchParams(window.location.search).get('adaptive')
      if (handsFree && !endSent && (adaptive === '1' || adaptive === '2') &&
          reply?.type === 'endpoint_hint' && reply.turn_id === turnId) {
        port.postMessage({ type: 'endpoint', turnId, complete: reply.complete === true, hasWords: adaptive === '1' && reply.has_words === true } satisfies CaptureCommand)
        return
      }
      if (reply?.type === 'error' && (reply.turn_id === undefined || reply.turn_id === turnId)) {
        fail(`The server rejected the recording (${reply.code}).`)
      } else if (endSent && reply?.type === 'turn_ended' && reply.turn_id === turnId) {
        if (reply.received_bytes !== pcmBytes) {
          fail('The server reported a different audio byte count.')
          return
        }
        awaitingWav = true
        acknowledgedAt = receivedAt
        wavEncodeMs = readDuration(reply.wav_encode_ms)
        setState({ phase: 'awaiting-wav', bytes: pcmBytes })
        window.clearTimeout(timeout)
        timeout = window.setTimeout(() => fail('Timed out waiting for the server recording.'), finishTimeoutMilliseconds)
      }
    }

    function send(data: string | ArrayBuffer) {
      if (socket.readyState !== WebSocket.OPEN) {
        onDisconnect()
        return false
      }
      try {
        socket.send(data)
        return true
      } catch {
        fail('Could not send the recording.')
        return false
      }
    }

    function onCapture({ data }: MessageEvent<CaptureMessage>) {
      if (data.turnId !== turnId || endSent) return
      if (data.type === 'pcm') {
        if (socket.bufferedAmount + data.bytes.byteLength > maxQueuedAudioBytes) {
          fail('The connection was too slow to stream the recording.')
        } else if (send(data.bytes)) {
          pcmBytes += data.bytes.byteLength
        }
      } else if (stopping) {
        endpointMs = data.endpointMs
        endSentAt = performance.now()
        endSent = send(JSON.stringify({ type: 'turn_end', turn_id: turnId, pcm_bytes: pcmBytes }))
        if (endSent) {
          pageTurns.current++
          if (handsFree) waitForProcessing(socket, turnId)
        }
      }
    }

    function stop() {
      if (stopping) return
      stopping = true
      releasedAt = performance.now()
      setState({ phase: 'finishing' })
      port.postMessage({ type: 'stop', turnId } satisfies CaptureCommand)
      timeout = window.setTimeout(() => fail('Timed out waiting for the recording to finish.'), finishTimeoutMilliseconds)
    }

    function cancelHandsFree() {
      if (!handsFree || endSent) return
      dispose()
      port.postMessage({ type: 'cancel', turnId } satisfies CaptureCommand)
      if (send(JSON.stringify({ type: 'turn_cancel', turn_id: turnId }))) setState({ phase: 'idle' })
    }

    function onMicrophoneStopped() {
      if (handsFree) cancelHandsFree()
      else if (!endSent) fail('The microphone stopped before the turn finished.')
    }

    active.current = { dispose, stop, onMicrophoneStopped, cancelHandsFree }
    if (!handsFree) window.addEventListener('blur', stop)
    socket.addEventListener('close', onDisconnect)
    socket.addEventListener('error', onDisconnect)
    socket.addEventListener('message', onReply)
    port.addEventListener('message', onCapture)
    port.start()
    if (!send(JSON.stringify({
      type: 'turn_start', turn_id: turnId, sample_rate: sampleRate, channels: 1, format: 'pcm_s16le',
      ...(handsFree && { hands_free: true }),
      ...(interruptedReadback && { interrupted_readback: true }),
    }))) return false

    port.postMessage({
      type: 'start', turnId, chunkSamples: Math.max(1, Math.round(sampleRate * chunkMilliseconds / 1000)),
      ...(handsFree && { handsFree: true }),
    } satisfies CaptureCommand)
    setState({ phase: 'recording' })
    return true
  }

  function stop() {
    active.current?.stop()
  }

  function reset() {
    cancelResults.current?.()
    cancelProcessing.current?.()
    setState({ phase: 'idle' })
    setWav(null)
    setTranscript(null)
    setBookingDraft(null)
    setTiming(null)
  }

  return {
    reset, state, wav, transcript, bookingDraft, timing, processing, start, stop,
    cancelHandsFree: () => active.current?.cancelHandsFree(),
    clearDraft: () => setBookingDraft(null),
  }
}
