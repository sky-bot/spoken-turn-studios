import { useEffect, useRef, useState, type RefObject } from 'react'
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
const transcriptTimeoutMilliseconds = 12000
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
) {
  const [state, setState] = useState<RecordingState>({ phase: 'idle' })
  const [wav, setWav] = useState<Blob | null>(null)
  const [transcript, setTranscript] = useState<TranscriptState | null>(null)
  const [timing, setTiming] = useState<TurnTiming | null>(null)
  const cancelTranscript = useRef<(() => void) | null>(null)
  const active = useRef<{ stop: () => void; dispose: () => void; onMicrophoneStopped: () => void } | null>(null)

  useEffect(() => () => {
    active.current?.dispose()
    cancelTranscript.current?.()
  }, [])
  useEffect(() => {
    if (!microphoneActive) active.current?.onMicrophoneStopped()
  }, [microphoneActive])

  function waitForTranscript(socket: WebSocket, turnId: string, audioTiming: TurnTiming) {
    setTranscript({ phase: 'pending' })
    const deadline = window.setTimeout(() => {
      finish({ phase: 'error', message: 'No transcript arrived from the server.' })
    }, transcriptTimeoutMilliseconds)

    function cleanup() {
      window.clearTimeout(deadline)
      socket.removeEventListener('message', onMessage)
      socket.removeEventListener('close', onDisconnect)
      socket.removeEventListener('error', onDisconnect)
      cancelTranscript.current = null
    }

    function finish(result: TranscriptState) {
      cleanup()
      setTranscript(result)
    }

    function onDisconnect() {
      finish({ phase: 'error', message: 'The connection closed before the transcript arrived.' })
    }

    function onMessage({ data }: MessageEvent) {
      const receivedAt = performance.now()
      const reply = readReply(data)
      if (reply?.turn_id !== turnId) return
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
        finish({ phase: 'received', text: reply.text.trim() })
      } else if (reply.type === 'transcription_error') {
        finish({ phase: 'error', message: 'The server could not transcribe this recording.' })
      }
    }

    cancelTranscript.current = cleanup
    socket.addEventListener('message', onMessage)
    socket.addEventListener('close', onDisconnect)
    socket.addEventListener('error', onDisconnect)
  }

  function start() {
    const connection = socketRef.current
    const capture = captureRef.current
    if (active.current || !capture || connection?.readyState !== WebSocket.OPEN) return false

    cancelTranscript.current?.()
    setTranscript(null)
    setTiming(null)
    const socket = connection
    const { port, sampleRate } = capture
    const turnId = crypto.randomUUID()
    const startedAt = performance.now()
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
      port.postMessage({ type: 'stop', turnId } satisfies CaptureCommand)
      // Closing an interrupted connection discards its unfinished server turn.
      if (socket.readyState === WebSocket.OPEN) socket.close()
      setState({ phase: 'error', message })
    }

    function onDisconnect() {
      fail('The connection dropped before the turn finished.')
    }

    function onReply({ data }: MessageEvent) {
      const receivedAt = performance.now()
      if (data instanceof ArrayBuffer) {
        if (!awaitingWav) return
        const audioTiming: TurnTiming = {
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
        waitForTranscript(socket, turnId, audioTiming)
        return
      }
      const reply = readReply(data)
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
        endSentAt = performance.now()
        endSent = send(JSON.stringify({ type: 'turn_end', turn_id: turnId, pcm_bytes: pcmBytes }))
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

    function onMicrophoneStopped() {
      if (!endSent) fail('The microphone stopped before the turn finished.')
    }

    active.current = { dispose, stop, onMicrophoneStopped }
    window.addEventListener('blur', stop)
    socket.addEventListener('close', onDisconnect)
    socket.addEventListener('error', onDisconnect)
    socket.addEventListener('message', onReply)
    port.addEventListener('message', onCapture)
    port.start()
    if (!send(JSON.stringify({
      type: 'turn_start', turn_id: turnId, sample_rate: sampleRate, channels: 1, format: 'pcm_s16le',
    }))) return false

    port.postMessage({
      type: 'start', turnId, chunkSamples: Math.max(1, Math.round(sampleRate * chunkMilliseconds / 1000)),
    } satisfies CaptureCommand)
    setState({ phase: 'recording' })
    return true
  }

  function stop() {
    active.current?.stop()
  }

  return { state, wav, transcript, timing, start, stop }
}
